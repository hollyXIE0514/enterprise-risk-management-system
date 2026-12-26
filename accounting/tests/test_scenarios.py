"""情景区分析测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_definitions(self):
        codes = {s["code"] for s in service.scenario_definitions()}
        self.assertTrue({"base", "fx_up", "commodity_down", "stress"} <= codes)

    def test_fx_scenario_changes_reserve(self):
        result = service.scenario_analysis(self.conn, {"code": "fx_up"})
        self.assertEqual(result["scenario"]["code"], "fx_up")
        self.assertEqual(result["skipped"], 0)
        self.assertNotEqual(result["base"]["reserve"], result["summary"]["reserve"])
        self.assertTrue(all("relationId" in row for row in result["rows"]))

    def test_group_scenario(self):
        result = service.group_scenario_analysis(self.conn, {"code": "fx_up"})
        self.assertEqual(result["scenario"]["code"], "fx_up")
        self.assertTrue(result["entities"])
        self.assertNotEqual(result["base"]["netReserve"], result["scenarioTotals"]["netReserve"])
        self.assertAlmostEqual(result["scenarioTotals"]["exposure"], result["base"]["exposure"] * 1.05, places=2)
        self.assertIn("translation", result["delta"])

    def test_group_scenario_alerts(self):
        result = service.group_scenario_analysis(self.conn, {"code": "stress"})
        self.assertTrue(result["alerts"])
        self.assertTrue(any(a["code"] == "SCENARIO_RESERVE" for a in result["alerts"]))

    def test_scenario_thresholds_are_configurable(self):
        admin = {"name": "管理员", "role": "admin"}
        service.set_scenario_settings(self.conn, {
            "reservePct": 3.0, "exposurePct": 3.0, "translationAbs": 0,
        }, admin)
        result = service.group_scenario_analysis(self.conn, {"code": "stress"})
        self.assertFalse(result["alerts"])
        service.set_scenario_settings(self.conn, {
            "reservePct": 0, "exposurePct": 0, "translationAbs": 0,
        }, admin)
        self.assertFalse(service.group_scenario_analysis(self.conn, {"code": "stress"})["alerts"])

    def test_scenario_alert_ack_and_ignore(self):
        running = service.group_scenario_analysis(self.conn, {"code": "stress"})
        self.assertTrue(running["alerts"])
        alert_id = running["alerts"][0]["id"]
        service.set_scenario_alert_state(self.conn, alert_id, "ack", "已复核", {"name": "陈可"})
        after = service.group_scenario_analysis(self.conn, {"code": "stress"})
        self.assertEqual(after["alerts"][0]["status"], "ack")
        service.set_scenario_alert_state(self.conn, alert_id, "ignore", "本期忽略", {"name": "陈可"})
        ignored = service.group_scenario_analysis(self.conn, {"code": "stress"})
        self.assertEqual(ignored["alerts"][0]["status"], "ignored")

    def test_custom_shock(self):
        result = service.scenario_analysis(self.conn, {"fx": 0.0, "commodity": 0.1, "rateBps": 0})
        self.assertEqual(result["scenario"]["code"], "custom")
        self.assertEqual(result["scenario"]["label"], "自定义情景")
        self.assertIn("商品 +10.00%", result["scenario"]["description"])
        self.assertEqual(result["base"]["reserve"], result["summary"]["reserve"])

    def test_custom_shock_validation(self):
        with self.assertRaises(ValueError):
            service.scenario_analysis(self.conn, {"fx": -1.0})
        with self.assertRaises(ValueError):
            service.scenario_analysis(self.conn, {"commodity": 11.0})


if __name__ == "__main__":
    unittest.main()
