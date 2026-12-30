"""上游新快照自动同步测试。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, bundles, db, service, upstream_store  # noqa: E402

PACKAGE = json.loads((ROOT / "examples/upstream-package.synthetic.json").read_text(encoding="utf-8"))


def option_package():
    package = deepcopy(PACKAGE)
    terms = package["derivatives"]["proposals"][0]["contract_terms"]
    terms["instrument_kind"] = "option"
    terms.pop("price", None)
    terms["components"] = [
        {"product": "OTC_COLLAR", "side": "LONG", "right": "CALL", "quantity_tonnes": 40,
         "strike_cny_per_tonne": 72000, "premium_per_tonne": 123.45,
         "exercise_style": "EUROPEAN", "model": "BLACK76"},
        {"product": "OTC_COLLAR", "side": "SHORT", "right": "PUT", "quantity_tonnes": 40,
         "strike_cny_per_tonne": 68000, "premium_per_tonne": -20.25,
         "exercise_style": "EUROPEAN", "model": "BLACK76"},
    ]
    return package


def changed_option_package():
    package = option_package()
    package["case"]["generation_id"] = "GEN-DEMO-2"
    package["derivatives"]["generation_id"] = "GEN-DEMO-2"
    package["derivatives"]["exposures"][0]["designated_quantity"] = 25
    terms = package["derivatives"]["proposals"][0]["contract_terms"]
    terms["notional"] = 30
    terms["components"][0]["strike_cny_per_tonne"] = 73000
    terms["components"][1]["strike_cny_per_tonne"] = 69000
    for component in terms["components"]:
        component["exercise_style"] = "AMERICAN"
        component["model"] = "CONDITIONAL_PATH_MONTE_CARLO"
    package["derivatives"]["model_runs"][0]["results"] = {
        "instrument_fv": 111000, "hedged_pv": -99000,
    }
    return package


class BundleAutosyncTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.env = mock.patch.dict(os.environ, {"HAA_MODE": "connected"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.conn.close()
        os.unlink(self.path)

    def test_changed_generation_updates_existing_relation_and_derivations(self):
        first = bundles.import_package(self.conn, option_package(), self.accountant)
        rid = first["relations"][0]["relationId"]
        counts_after_first = {t: self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                              for t in ("hedge_relation", "instrument", "exposure")}
        old = service.get_relation(self.conn, rid)
        self.assertEqual(old["hedged"]["amount"], 40.0)
        self.assertEqual(old["instrument"]["notional"], 40.0)
        self.assertEqual(old["valuation"]["model"], "BLACK76")
        self.assertIn("欧式", old["instrument"]["rate"])

        changed = changed_option_package()
        result = bundles.import_package(self.conn, changed, self.accountant)
        self.assertEqual(result["status"], "UPDATED_FOR_REVIEW")
        self.assertEqual(len(result["updated"]), 1)
        self.assertEqual([x["relationId"] for x in result["relations"]], [rid])
        labels = {x["field"] for x in result["updated"][0]["changes"]}
        self.assertTrue({"被套期项目数量", "套期工具名义数量", "套期比率",
                         "价格条款", "估值模型"}.issubset(labels))

        new = service.get_relation(self.conn, rid)
        self.assertEqual(new["status"], "pending")
        self.assertEqual(new["hedged"]["amount"], 25.0)
        self.assertEqual(new["instrument"]["notional"], 30.0)
        self.assertAlmostEqual(new["ratio"], 1.2, places=4)
        self.assertIn("美式", new["instrument"]["rate"])
        self.assertNotIn("欧式", new["instrument"]["rate"])
        self.assertEqual(new["valuation"]["model"], "CONDITIONAL_PATH_MONTE_CARLO")
        self.assertEqual(new["valuation"]["instrumentFV"], 111000.0)
        self.assertEqual(new["valuation"]["hedgedPV"], -99000.0)

        # 不新建关系/工具/敞口，只更新原记录；旧版本进入待复核。
        for table, count in counts_after_first.items():
            self.assertEqual(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], count)
        row = self.conn.execute("SELECT version, doc_status, doc_complete FROM hedge_relation WHERE id = ?", (rid,)).fetchone()
        self.assertEqual((row["version"], row["doc_status"], row["doc_complete"]), (2, "pending", 0))
        self.assertEqual(self.conn.execute("SELECT generation_id FROM bundle_link WHERE relation_id = ?", (rid,)).fetchone()[0],
                         "GEN-DEMO-2")
        self.assertTrue(any("同步上游变更" in (x["action"] or "") for x in self.conn.execute(
            "SELECT action FROM audit_log WHERE object_id = ?", (rid,))))

    def test_same_generation_changed_payload_is_not_ignored(self):
        bundles.import_package(self.conn, option_package(), self.accountant)
        changed = option_package()
        terms = changed["derivatives"]["proposals"][0]["contract_terms"]
        terms["notional"] = 45
        terms["components"][0]["strike_cny_per_tonne"] = 73000
        result = bundles.import_package(self.conn, changed, self.accountant)
        self.assertEqual(result["status"], "UPDATED_FOR_REVIEW")
        rid = result["relations"][0]["relationId"]
        self.assertEqual(service.get_relation(self.conn, rid)["instrument"]["notional"], 45.0)

    def test_closed_period_rejects_auto_update_without_mutation(self):
        first = bundles.import_package(self.conn, option_package(), self.accountant)
        rid = first["relations"][0]["relationId"]
        self.conn.execute("INSERT INTO period_close(period, status, closed_by, closed_at) VALUES ('2026-12', 'closed', 'tester', datetime('now'))")
        self.conn.commit()
        with self.assertRaises(bundles.BundleError):
            bundles.import_package(self.conn, changed_option_package(), self.accountant)
        self.assertEqual(service.get_relation(self.conn, rid)["hedged"]["amount"], 40.0)
        self.assertEqual(self.conn.execute("SELECT generation_id FROM bundle_link WHERE relation_id = ?", (rid,)).fetchone()[0],
                         "GEN-DEMO-1")

    def test_changed_same_bundle_id_replaces_raw_archive_hash(self):
        bundles.import_package(self.conn, option_package(), self.accountant)
        changed = option_package()
        changed["derivatives"]["proposals"][0]["contract_terms"]["notional"] = 45
        bundles.import_package(self.conn, changed, self.accountant)
        row = self.conn.execute(
            "SELECT payload_hash, payload_json FROM upstream_bundle WHERE bundle_type = 'derivatives'"
        ).fetchone()
        self.assertEqual(row["payload_hash"], upstream_store._hash(changed["derivatives"]))
        self.assertEqual(json.loads(row["payload_json"])["proposals"][0]["contract_terms"]["notional"], 45)


if __name__ == "__main__":
    unittest.main()
