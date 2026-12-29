"""有效性方法选择与指标测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, effectiveness_methods as methods, service  # noqa: E402


class EffectivenessMethodsTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def option_relation(self):
        return service.create_relation(self.conn, {
            "exposureId": "EXP-2026-003", "hedgeType": "fair_value", "type": "买入期权",
            "notional": 50000000, "rate": "固定 3.20%",
        })

    def test_recommendation_uses_instrument_and_available_history(self):
        self.assertEqual(methods.recommend("option", "commodity", 1)["method"], "hypothetical_derivative")
        self.assertEqual(methods.recommend("futures", "commodity", 5)["method"], "dollar_offset")
        self.assertEqual(methods.recommend("futures", "commodity", 6)["method"], "regression")
        self.assertEqual(methods.recommend("forward", "fx", 1)["method"], "dollar_offset")
        self.assertFalse(methods.options(5)[1]["available"])
        self.assertTrue(methods.options(6)[1]["available"])

    def test_regression_metrics_slope_and_r2(self):
        observations = [
            {"hedged_pv": x, "instrument_fv": -x}
            for x in (-100, -90, -110, -80, -120, -100)
        ]
        result = methods.metrics("regression", 100, -100, observations)
        self.assertTrue(result["available"])
        self.assertAlmostEqual(result["slope"], -1.0, places=4)
        self.assertAlmostEqual(result["r2"], 1.0, places=4)
        self.assertEqual(result["sampleSize"], 6)

    def test_new_option_gets_hypothetical_recommendation_and_can_confirm(self):
        relation = self.option_relation()
        state = relation["effectivenessMethod"]
        self.assertEqual(state["label"], "假设衍生品法")
        self.assertEqual(state["recommended"], "hypothetical_derivative")
        self.assertFalse(state["confirmed"])
        old = service.audit_log(self.conn)
        updated = service.set_effectiveness_method(
            self.conn, relation["id"],
            {"method": "hypothetical_derivative", "reason": "期权为非线性工具"},
            self.accountant,
        )
        self.assertTrue(updated["effectivenessMethod"]["confirmed"])
        self.assertEqual(updated["effectivenessMethod"]["code"], "hypothetical_derivative")
        self.assertIn("选择有效性评估方法", [row["action"] for row in service.audit_log(self.conn)])
        self.assertEqual(len(service.audit_log(self.conn)), len(old) + 1)

    def test_run_test_records_confirmed_method_label(self):
        service.set_effectiveness_method(
            self.conn, "H-2026-031",
            {"method": "hypothetical_derivative", "reason": "验证方法标签写入测试"},
            self.accountant,
        )
        updated = service.run_test(self.conn, "H-2026-031")
        self.assertEqual(updated["tests"][0]["method"], "假设衍生品法")
        self.assertEqual(updated["assessment"]["methodLabel"], "假设衍生品法")

    def test_regression_requires_six_observations(self):
        relation = self.option_relation()
        with self.assertRaisesRegex(ValueError, "至少需要 6 个"):
            service.set_effectiveness_method(
                self.conn, relation["id"], {"method": "regression", "reason": "尝试回归"},
                self.accountant,
            )


if __name__ == "__main__":
    unittest.main()
