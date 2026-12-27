"""Structured ineffective-cause, designation timing and gain-loss bridge tests."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class AnalysisImprovementTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_gain_loss_bridge_reconciles_for_every_default_relation(self):
        for row in self.conn.execute("SELECT id FROM hedge_relation ORDER BY id").fetchall():
            relation = service.get_relation(self.conn, row["id"])
            bridge = relation["gainLossBridge"]
            self.assertTrue(bridge["reconciled"], relation["id"])
            comps = {c["key"]: c["amount"] for c in bridge["components"]}
            if relation["type"] == "fair_value":
                self.assertIn("套期工具变动 + 被套期项目变动 = 无效部分", bridge["equation"])
                self.assertAlmostEqual(comps["instrument"] + comps["hedged"], comps["ineffective"], places=2)
            else:
                self.assertIn("套期工具变动 = 有效部分 + 无效部分 + 套期成本", bridge["equation"])
                self.assertAlmostEqual(comps["instrument"],
                                       comps["effective"] + comps["ineffective"] + comps["costOfHedging"],
                                       places=2)
                self.assertIn("hedged", comps)

    def test_designation_after_instrument_start_is_a_blocker(self):
        before = service.get_relation(self.conn, "H-2026-031")["designationTiming"]
        self.assertEqual(before["status"], "ok")
        self.conn.execute("UPDATE hedge_relation SET designated_on = '2026-11-03' WHERE id = 'H-2026-031'")
        self.conn.commit()
        after = service.get_relation(self.conn, "H-2026-031")["designationTiming"]
        self.assertEqual(after["status"], "late")
        self.assertIn("晚于套期工具开始日", " ".join(after["blockers"]))
        row = self.conn.execute("SELECT * FROM hedge_relation WHERE id = 'H-2026-031'").fetchone()
        blockers, warnings = service.inception_gate(self.conn, row)
        self.assertTrue(any("指定日" in item and "开始日" in item for item in blockers))

    def test_evidence_dated_before_designation_is_a_warning(self):
        self.conn.execute("UPDATE valuation SET as_of = '2026-10-31' WHERE relation_id = 'H-2026-031' AND is_primary = 1")
        self.conn.commit()
        timing = service.get_relation(self.conn, "H-2026-031")["designationTiming"]
        self.assertEqual(timing["status"], "warning")
        self.assertTrue(any("最早估值日" in item for item in timing["warnings"]))

    def test_structured_ineffective_cause_round_trip_and_validation(self):
        before_audit = self.conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
        result = service.set_ineffective_analysis(self.conn, "H-2026-031", {
            "causeCodes": ["basis", "timing"], "note": "现货与期货定价时点不同，基差扩大。",
            "decision": "rebalance", "evidence": "附件：期现基差分析表",
        }, self.accountant)
        self.assertEqual(result["causeCodes"], ["basis", "timing"])
        self.assertEqual(result["decision"], "rebalance")
        self.assertEqual(result["updatedBy"], self.accountant["name"])
        tr = service.get_relation(self.conn, "H-2026-031")
        self.assertEqual(tr["ineffectiveAnalysis"]["note"], "现货与期货定价时点不同，基差扩大。")
        self.assertEqual(tr["ineffectiveAnalysis"]["evidence"], "附件：期现基差分析表")
        self.assertGreater(self.conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0], before_audit)
        with self.assertRaises(ValueError):
            service.set_ineffective_analysis(self.conn, "H-2026-031", {"causeCodes": [], "note": "x"}, self.accountant)
        with self.assertRaises(ValueError):
            service.set_ineffective_analysis(self.conn, "H-2026-031", {"causeCodes": ["not-a-cause"], "note": "x"}, self.accountant)
        with self.assertRaises(ValueError):
            service.set_ineffective_analysis(self.conn, "H-2026-031", {"causeCodes": ["basis"], "note": ""}, self.accountant)


if __name__ == "__main__":
    unittest.main()
