"""Admin-managed internal-control band for the hedge ratio."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class RatioPolicyTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.admin = auth.authenticate(self.conn, "admin", "demo1234")
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_admin_policy_is_versioned_audited_and_old_relations_keep_band(self):
        before = service.ratio_control_policy(self.conn)
        self.assertEqual((before["floor"], before["cap"]), ("0.8000", "1.2500"))
        old_floor = service.get_relation(self.conn, "H-2026-031")["assessment"]["floor"]
        result = service.set_ratio_control_policy(self.conn, {
            "floor": 0.9, "cap": 1.1, "reason": "经财务与风险管理委员会批准",
            "effectiveFrom": "2026-12-27",
        }, self.admin)
        self.assertEqual((result["floor"], result["cap"]), ("0.9000", "1.1000"))
        self.assertEqual(result["version"], before["version"] + 1)
        self.assertEqual(result["updatedBy"], self.admin["name"])
        self.assertIn("经财务与风险管理委员会批准", result["reason"])
        self.assertEqual(result["history"][-1]["floor"], "0.8000")
        self.assertTrue(any(log["action"] == "修改套期比率内控区间" for log in service.audit_log(self.conn)))
        # Existing relation is frozen at its prior band.
        self.assertEqual(service.get_relation(self.conn, "H-2026-031")["assessment"]["floor"], old_floor)
        self.assertEqual(service.get_relation(self.conn, "H-2026-031")["assessment"]["cap"], "1.2500")

    def test_new_relation_inherits_current_band(self):
        service.set_ratio_control_policy(self.conn, {
            "floor": 0.9, "cap": 1.1, "reason": "新政策", "effectiveFrom": "2026-12-27",
        }, self.admin)
        created = service.create_relation(self.conn, {
            "exposureId": "EXP-2026-005", "type": "远期", "notional": 1200000, "rate": "7.0850",
        })
        assessment = service.get_relation(self.conn, created["id"])["assessment"]
        self.assertEqual((assessment["floor"], assessment["cap"]), ("0.9000", "1.1000"))

    def test_policy_validation_and_admin_only(self):
        before = service.ratio_control_policy(self.conn)
        for payload in (
            {"floor": 0, "cap": 1.25, "reason": "x"},
            {"floor": 0.8, "cap": 0.9, "reason": "x"},
            {"floor": 0.8, "cap": 1.25, "reason": ""},
            {"floor": "abc", "cap": 1.25, "reason": "x"},
        ):
            with self.assertRaises(ValueError):
                service.set_ratio_control_policy(self.conn, payload, self.admin)
        with self.assertRaises(PermissionError):
            service.set_ratio_control_policy(self.conn, {
                "floor": 0.9, "cap": 1.1, "reason": "x",
            }, self.accountant)
        after = service.ratio_control_policy(self.conn)
        self.assertEqual(after["version"], before["version"])

    def test_bootstrap_exposes_policy_with_relation_counts(self):
        policy = service.bootstrap(self.conn)["ratioPolicy"]
        self.assertEqual((policy["floor"], policy["cap"]), ("0.8000", "1.2500"))
        self.assertEqual(policy["relationCount"], 5)
        self.assertEqual(policy["legacyCount"], 5)

    def test_bundle_import_snapshots_policy_for_new_relations(self):
        from server import bundles
        from tests.test_bundles import PACKAGE

        service.set_ratio_control_policy(self.conn, {
            "floor": 0.9, "cap": 1.1, "reason": "新政策", "effectiveFrom": "2026-12-27",
        }, self.admin)
        with patch.dict(os.environ, {"HAA_MODE": "connected"}):
            result = bundles.import_package(self.conn, deepcopy(PACKAGE), self.accountant)
        relation = service.get_relation(self.conn, result["relations"][0]["relationId"])
        self.assertEqual((relation["assessment"]["floor"], relation["assessment"]["cap"]), ("0.9000", "1.1000"))


if __name__ == "__main__":
    unittest.main()
