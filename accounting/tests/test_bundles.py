"""上游数据包接入与会计包输出测试。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from copy import deepcopy
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, bundles, db, service  # noqa: E402

PACKAGE = json.loads((ROOT / "examples/upstream-package.synthetic.json").read_text(encoding="utf-8"))


class BundleTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")
        self.env = mock.patch.dict(os.environ, {"HAA_MODE": "connected"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.conn.close()
        os.unlink(self.path)

    def test_import_creates_pending_relation(self):
        result = bundles.import_package(self.conn, deepcopy(PACKAGE), self.accountant)
        self.assertEqual(result["status"], "READY_FOR_REVIEW")
        self.assertEqual(len(result["relations"]), 1)

        relation_id = result["relations"][0]["relationId"]
        relation = service.get_relation(self.conn, relation_id)
        self.assertEqual(relation["status"], "pending")
        self.assertEqual(relation["hedged"]["amount"], 40.0)
        self.assertAlmostEqual(relation["ratio"], 1.0, places=4)
        self.assertEqual(relation["valuation"]["model"], "")
        self.assertEqual(relation["valuation"]["modelLabel"], "上游未提供")

        link = self.conn.execute("SELECT * FROM bundle_link WHERE relation_id = ?", (relation_id,)).fetchone()
        self.assertEqual(link["case_bundle_id"], "CASE-DEMO-0001")
        self.assertEqual(link["derivatives_bundle_id"], "DERIV-DEMO-0001")

    def test_import_archives_upstream_bundles_for_lineage(self):
        result = bundles.import_package(self.conn, deepcopy(PACKAGE), self.accountant)
        relation_id = result["relations"][0]["relationId"]
        rows = self.conn.execute(
            "SELECT bundle_type, bundle_id, payload_hash, status FROM upstream_bundle ORDER BY bundle_type"
        ).fetchall()
        self.assertEqual([row["bundle_type"] for row in rows], ["case", "derivatives", "report"])
        self.assertTrue(all(row["status"] == "imported" and len(row["payload_hash"]) == 64 for row in rows))
        lineage = service.relation_lineage(self.conn, relation_id)
        self.assertEqual({item["bundleType"] for item in lineage["upstreamBundles"]},
                         {"case", "derivatives", "report"})
        self.assertEqual(len(lineage["upstreamBundles"]), 3)
        # Re-import is idempotent for both relations and raw archive.
        duplicate = bundles.import_package(self.conn, deepcopy(PACKAGE), self.accountant)
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM upstream_bundle").fetchone()[0], 3)

    def test_tonne_unit_is_displayed_as_tong(self):
        package = deepcopy(PACKAGE)
        exposure = package["derivatives"]["exposures"][0]
        exposure["open_quantity"]["unit"] = "tonne"
        exposure["quantity"]["unit"] = "tonne"
        package["derivatives"]["proposals"][0]["contract_terms"]["notional_unit"] = "tonne"
        bundles.import_package(self.conn, package, self.accountant)
        row = self.conn.execute("SELECT display_json FROM exposure WHERE id = ?", ("EXP-CU-001",)).fetchone()
        self.assertIn("40 吨", row["display_json"])
        data = service.bootstrap(self.conn)
        exp = next(x for x in data["exposures"] if x["id"] == "EXP-CU-001")
        self.assertEqual(exp["amountLabel"], "40 吨")

    def test_imported_instrument_kind_is_chinese(self):
        result = bundles.import_package(self.conn, deepcopy(PACKAGE), self.accountant)
        relation_id = result["relations"][0]["relationId"]
        self.assertEqual(service.get_relation(self.conn, relation_id)["instrument"]["kind"], "期货")
        # Simulate an older imported row that still carries the English display label.
        row = self.conn.execute("SELECT display_json FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
        display = json.loads(row["display_json"])
        display["instrumentKindLabel"] = "futures"
        self.conn.execute("UPDATE hedge_relation SET display_json = ? WHERE id = ?",
                          (json.dumps(display, ensure_ascii=False), relation_id))
        self.conn.commit()
        self.assertEqual(service.get_relation(self.conn, relation_id)["instrument"]["kind"], "期货")

    def test_imported_option_builds_readable_price_terms(self):
        package = deepcopy(PACKAGE)
        terms = package["derivatives"]["proposals"][0]["contract_terms"]
        terms["instrument_kind"] = "option"
        terms.pop("price", None)
        terms["description"] = "测试场外领口"
        terms["components"] = [
            {"product": "OTC_COLLAR", "side": "LONG", "right": "CALL", "quantity_tonnes": 40,
             "strike_cny_per_tonne": 72000, "premium_per_tonne": 123.45, "exercise_style": "EUROPEAN",
             "model": "BLACK76"},
            {"product": "OTC_COLLAR", "side": "SHORT", "right": "PUT", "quantity_tonnes": 40,
             "strike_cny_per_tonne": 68000, "premium_per_tonne": -20.25, "exercise_style": "EUROPEAN",
             "model": "BLACK76"},
        ]
        result = bundles.import_package(self.conn, package, self.accountant)
        relation_id = result["relations"][0]["relationId"]
        relation = service.get_relation(self.conn, relation_id)
        rate = relation["instrument"]["rate"]
        self.assertIn("买入看涨", rate)
        self.assertIn("72,000", rate)
        self.assertIn("卖出看跌", rate)
        self.assertIn("净权利金", rate)
        self.assertIn("欧式", rate)
        self.assertEqual(relation["instrument"]["kind"], "期权")
        self.assertEqual(relation["valuation"]["model"], "BLACK76")
        self.assertEqual(relation["valuation"]["modelLabel"], "Black-76")
        # A legacy/display-only gap can still fall back to the stored structured summary.
        row = self.conn.execute("SELECT display_json FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
        display = json.loads(row["display_json"])
        display["rate"] = ""
        self.conn.execute("UPDATE hedge_relation SET display_json = ? WHERE id = ?",
                          (json.dumps(display, ensure_ascii=False), relation_id))
        self.conn.commit()
        self.assertIn("行权价", service.get_relation(self.conn, relation_id)["instrument"]["rate"])

    def test_full_chain_and_export(self):
        result = bundles.import_package(self.conn, deepcopy(PACKAGE), self.accountant)
        relation_id = result["relations"][0]["relationId"]

        service.approve(self.conn, relation_id, self.reviewer, "approved")
        service.run_test(self.conn, relation_id)
        service.generate_entries(self.conn, relation_id, self.accountant)

        bundle = bundles.export_bundle(self.conn, [relation_id])
        self.assertEqual(bundle["kind"], "HedgeAccountingBundle")
        self.assertEqual(bundle["case_bundle_id"], "CASE-DEMO-0001")
        self.assertEqual(bundle["derivatives_bundle_id"], "DERIV-DEMO-0001")
        self.assertEqual(len(bundle["relations"]), 1)

        relation = bundle["relations"][0]
        self.assertEqual(relation["measurement"]["ineffective"], 4400.0)
        self.assertTrue(relation["journals"])
        self.assertTrue(relation["document"]["validation"]["passed"])

    def test_non_success_rejected(self):
        package = deepcopy(PACKAGE)
        package["case"]["outcome"] = "INSUFFICIENT_DATA"
        with self.assertRaises(bundles.BundleError):
            bundles.import_package(self.conn, package, self.accountant)

    def test_identity_not_confirmed(self):
        package = deepcopy(PACKAGE)
        package["case"]["identity_status"] = "AMBIGUOUS"
        with self.assertRaises(bundles.BundleError):
            bundles.import_package(self.conn, package, self.accountant)

    def test_generation_mismatch(self):
        package = deepcopy(PACKAGE)
        package["derivatives"]["generation_id"] = "GEN-OTHER"
        with self.assertRaises(bundles.BundleError):
            bundles.import_package(self.conn, package, self.accountant)

    def test_locked_open_mismatch(self):
        package = deepcopy(PACKAGE)
        package["derivatives"]["exposures"][0]["open_quantity"]["value"] = 35
        result = bundles.import_package(self.conn, package, self.accountant)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertTrue(result["gaps"])

    def test_missing_open_quantity(self):
        package = deepcopy(PACKAGE)
        del package["derivatives"]["exposures"][0]["open_quantity"]
        result = bundles.import_package(self.conn, package, self.accountant)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("open_quantity", result["gaps"][0])

    def test_duplicate_import_returns_existing_relations(self):
        # 集成说明 6.4 / 编排契约：重复导入幂等返回已有关系，不重复建账。
        first = bundles.import_package(self.conn, deepcopy(PACKAGE), self.accountant)
        second = bundles.import_package(self.conn, deepcopy(PACKAGE), self.accountant)
        self.assertTrue(second["duplicate"])
        self.assertEqual(second["status"], "ALREADY_IMPORTED")
        self.assertEqual([r["relationId"] for r in second["relations"]],
                         [r["relationId"] for r in first["relations"]])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 6)

    def test_bundle_import_rollback(self):
        from server import batches

        result = bundles.import_package(self.conn, deepcopy(PACKAGE), self.accountant)
        relation_id = result["relations"][0]["relationId"]
        batch_id = result["batchId"]
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 6)

        batches.rollback(self.conn, batch_id, self.accountant)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 5)
        self.assertIsNone(self.conn.execute(
            "SELECT 1 FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone())

    def test_rollback_blocked_after_approval(self):
        from server import batches

        result = bundles.import_package(self.conn, deepcopy(PACKAGE), self.accountant)
        service.approve(self.conn, result["relations"][0]["relationId"], self.reviewer, "approved")
        with self.assertRaises(ValueError):
            batches.rollback(self.conn, result["batchId"], self.accountant)

    def test_unquantified_branch_is_gap(self):
        package = deepcopy(PACKAGE)
        package["derivatives"]["proposals"][0]["branch_status"] = "VALUATION_SUSPENDED"
        result = bundles.import_package(self.conn, package, self.accountant)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertTrue(any("未量化" in gap for gap in result["gaps"]))


if __name__ == "__main__":
    unittest.main()
