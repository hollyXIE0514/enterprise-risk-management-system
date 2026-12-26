"""多主体合并测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402


class ConsolidationTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_summary(self):
        data = service.consolidation(self.conn)
        self.assertEqual(data["summary"]["entities"], 2)
        self.assertEqual(data["summary"]["relations"], 5)
        self.assertEqual(data["summary"]["active"], 4)
        self.assertAlmostEqual(data["summary"]["reserve"], 588000.0, places=2)
        self.assertAlmostEqual(data["summary"]["ineffective"], -49000.0, places=2)

    def test_second_entity_included(self):
        data = service.consolidation(self.conn)
        group = next(e for e in data["entities"] if e["id"] == "E-002")
        self.assertEqual(group["relations"], 1)
        self.assertAlmostEqual(group["reserve"], 400000.0, places=2)

    def test_functional_currency_translation(self):
        self.conn.execute("UPDATE entity SET functional_currency = 'USD' WHERE id = 'E-002'")
        self.conn.commit()
        data = service.consolidation(self.conn)
        e2 = next(e for e in data["entities"] if e["id"] == "E-002")
        self.assertEqual(e2["currency"], "USD")
        self.assertAlmostEqual(e2["fxRate"], 7.05, places=4)
        self.assertAlmostEqual(e2["localReserve"], 400000.0, places=2)
        self.assertAlmostEqual(e2["reserve"], 2820000.0, places=2)
        self.assertEqual(data["groupCurrency"], "CNY")
        self.assertAlmostEqual(data["summary"]["reserve"], 3008000.0, places=2)

    def test_elimination_is_translated_to_group_currency(self):
        self.conn.execute("UPDATE entity SET functional_currency = 'USD' WHERE id = 'E-002'")
        self.conn.commit()
        before = service.consolidation(self.conn)
        service.add_elimination(self.conn, {
            "fromEntityId": "E-002", "toEntityId": "E-001", "effect": "reserve",
            "amount": 100000, "currency": "USD",
        }, {"name": "陈可"})
        after = service.consolidation(self.conn)
        self.assertAlmostEqual(after["netSummary"]["reserve"], before["grossSummary"]["reserve"] - 705000, places=2)

    def test_elimination_reduces_net_reserve(self):
        before = service.consolidation(self.conn)
        item = service.add_elimination(self.conn, {
            "fromEntityId": "E-001", "toEntityId": "E-002",
            "effect": "reserve", "amount": 100000, "note": "内部储备抵销",
        }, {"name": "陈可"})
        self.assertTrue(item["id"].startswith("ELIM-"))
        after = service.consolidation(self.conn)
        self.assertEqual(after["summary"]["reserve"], before["summary"]["reserve"])
        self.assertAlmostEqual(after["netSummary"]["reserve"], before["summary"]["reserve"] - 100000, places=2)
        self.assertEqual(after["eliminationSummary"]["count"], 1)

    def test_internal_exposure_generates_and_consumes_suggestion(self):
        service.set_exposure_counterparty(self.conn, "EXP-2026-001", {"counterpartyEntityId": "E-002"}, {"name": "陈可"})
        data = service.consolidation(self.conn)
        suggestion = next(x for x in data["suggestions"] if x["sourceExposureId"] == "EXP-2026-001")
        self.assertEqual(suggestion["effect"], "exposure")
        self.assertTrue(suggestion["amount"] > 0)
        service.add_elimination(self.conn, {
            "fromEntityId": suggestion["fromEntityId"], "toEntityId": suggestion["toEntityId"],
            "effect": suggestion["effect"], "amount": suggestion["amount"],
            "reference": suggestion["reference"],
        }, {"name": "陈可"})
        after = service.consolidation(self.conn)
        self.assertFalse(any(x["reference"] == suggestion["reference"] for x in after["suggestions"]))

    def test_mirrored_internal_exposures_pair(self):
        a = self.conn.execute("SELECT * FROM exposure WHERE id = 'EXP-2026-001'").fetchone()
        self.conn.execute(
            "UPDATE exposure SET notional = ?, currency = ?, risk = ?, maturity = ? WHERE id = 'EXP-2026-003'",
            (a["notional"], a["currency"], a["risk"], a["maturity"]),
        )
        self.conn.commit()
        service.set_exposure_counterparty(self.conn, "EXP-2026-001", {"counterpartyEntityId": "E-002"}, {"name": "陈可"})
        service.set_exposure_counterparty(self.conn, "EXP-2026-003", {"counterpartyEntityId": "E-001"}, {"name": "陈可"})
        data = service.consolidation(self.conn)
        pair = next(x for x in data["suggestions"] if x.get("paired") and "EXP-2026-001" in x["matchedExposureIds"])
        self.assertEqual(set(pair["matchedExposureIds"]), {"EXP-2026-001", "EXP-2026-003"})
        self.assertEqual(data["suggestionSummary"]["paired"], 1)

    def test_batch_accept_paired_suggestions(self):
        a = self.conn.execute("SELECT * FROM exposure WHERE id = 'EXP-2026-001'").fetchone()
        self.conn.execute(
            "UPDATE exposure SET notional = ?, currency = ?, risk = ?, maturity = ? WHERE id = 'EXP-2026-003'",
            (a["notional"], a["currency"], a["risk"], a["maturity"]),
        )
        self.conn.commit()
        service.set_exposure_counterparty(self.conn, "EXP-2026-001", {"counterpartyEntityId": "E-002"}, {"name": "陈可"})
        service.set_exposure_counterparty(self.conn, "EXP-2026-003", {"counterpartyEntityId": "E-001"}, {"name": "陈可"})
        paired = [x["id"] for x in service.consolidation(self.conn)["suggestions"] if x.get("paired")]
        result = service.accept_eliminations(self.conn, paired, {"name": "陈可", "role": "admin"})
        self.assertEqual(result["summary"]["accepted"], len(paired))
        self.assertEqual(result["summary"]["failed"], 0)
        again = service.accept_eliminations(self.conn, paired, {"name": "陈可", "role": "admin"})
        self.assertEqual(again["summary"]["accepted"], 0)
        self.assertEqual(again["summary"]["failed"], len(paired))

    def _setup_many(self, right_amount):
        a = self.conn.execute("SELECT * FROM exposure WHERE id = 'EXP-2026-001'").fetchone()
        for exp_id, amount in (("EXP-2026-005", 500000), ("EXP-2026-003", right_amount)):
            self.conn.execute(
                "UPDATE exposure SET notional = ?, currency = ?, risk = ?, maturity = ? WHERE id = ?",
                (amount, a["currency"], a["risk"], a["maturity"], exp_id),
            )
        self.conn.commit()
        service.set_exposure_counterparty(self.conn, "EXP-2026-001", {"counterpartyEntityId": "E-002"}, {"name": "陈可"})
        service.set_exposure_counterparty(self.conn, "EXP-2026-005", {"counterpartyEntityId": "E-002"}, {"name": "陈可"})
        service.set_exposure_counterparty(self.conn, "EXP-2026-003", {"counterpartyEntityId": "E-001"}, {"name": "陈可"})

    def test_one_to_many_group_matching(self):
        self._setup_many(1500000)
        suggestion = next(x for x in service.consolidation(self.conn)["suggestions"]
                          if x.get("matchType") == "group")
        self.assertTrue(suggestion["paired"])
        self.assertEqual(set(suggestion["matchedExposureIds"]),
                         {"EXP-2026-001", "EXP-2026-005", "EXP-2026-003"})
        self.assertAlmostEqual(suggestion["amount"], 1500000.0, places=2)

    def test_mismatch_can_be_adjusted_and_confirmed(self):
        self._setup_many(2000000)
        suggestion = next(x for x in service.consolidation(self.conn)["suggestions"]
                          if x.get("matchType") == "mismatch")
        result = service.accept_elimination(
            self.conn, suggestion["id"], {"name": "陈可", "role": "admin"},
            amount=1500000, note="人工确认实际抵销金额",
        )
        self.assertAlmostEqual(result["amount"], 1500000.0, places=2)
        after = service.consolidation(self.conn)
        self.assertFalse(any(x["id"] == suggestion["id"] for x in after["suggestions"]))

    def test_mismatch_adjustment_requires_positive_amount(self):
        self._setup_many(2000000)
        suggestion = next(x for x in service.consolidation(self.conn)["suggestions"]
                          if x.get("matchType") == "mismatch")
        with self.assertRaises(ValueError):
            service.accept_elimination(self.conn, suggestion["id"], {"name": "陈可", "role": "admin"}, amount=0)

    def test_group_amount_mismatch_is_flagged(self):
        self._setup_many(2000000)
        suggestion = next(x for x in service.consolidation(self.conn)["suggestions"]
                          if x.get("matchType") == "mismatch")
        self.assertFalse(suggestion["paired"])
        self.assertAlmostEqual(suggestion["mismatchAmount"], 500000.0, places=2)

    def test_entity_detail_contains_internal_exposure_and_elimination(self):
        service.set_exposure_counterparty(self.conn, "EXP-2026-001", {"counterpartyEntityId": "E-002"}, {"name": "陈可"})
        suggestion = next(x for x in service.consolidation(self.conn)["suggestions"]
                          if x["sourceExposureId"] == "EXP-2026-001")
        service.add_elimination(self.conn, {
            "fromEntityId": "E-001", "toEntityId": "E-002", "effect": "exposure",
            "amount": suggestion["amount"], "reference": suggestion["reference"],
        }, {"name": "陈可"})
        detail = service.consolidation_entity_detail(self.conn, "E-001")
        self.assertEqual(detail["entityName"], "华东制造有限公司")
        self.assertTrue(detail["eliminations"])
        self.assertTrue(any(x["id"] == "EXP-2026-001" for x in detail["internalExposures"]))

    def test_hierarchy_rule_relationship(self):
        service.set_entity_parent(self.conn, "E-001", "E-002", {"name": "管理员", "role": "admin"})
        service.set_exposure_counterparty(self.conn, "EXP-2026-001", {"counterpartyEntityId": "E-002"}, {"name": "陈可"})
        data = service.consolidation(self.conn)
        entity = next(e for e in data["entities"] if e["id"] == "E-001")
        self.assertEqual(entity["parentId"], "E-002")
        self.assertEqual(entity["level"], 1)
        suggestion = next(x for x in data["suggestions"] if x["sourceExposureId"] == "EXP-2026-001")
        self.assertEqual(suggestion["relationship"], "母子公司")
        self.assertIn("hierarchyRules", data)
        self.assertTrue(any(r["childId"] == "E-001" for r in data["hierarchyRules"]))

    def test_internal_counterparty_cannot_be_self(self):
        with self.assertRaises(ValueError):
            service.set_exposure_counterparty(self.conn, "EXP-2026-001", {"counterpartyEntityId": "E-001"}, {"name": "陈可"})

    def test_elimination_rejects_same_entity(self):
        with self.assertRaises(ValueError):
            service.add_elimination(self.conn, {
                "fromEntityId": "E-001", "toEntityId": "E-001",
                "effect": "reserve", "amount": 1,
            }, {"name": "陈可"})

    def test_entities_sum_to_total(self):
        data = service.consolidation(self.conn)
        self.assertAlmostEqual(sum(e["reserve"] for e in data["entities"]), data["summary"]["reserve"], places=2)
        self.assertEqual(sum(e["relations"] for e in data["entities"]), data["summary"]["relations"])


if __name__ == "__main__":
    unittest.main()
