"""用户、主体与数据范围测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, previews, service  # noqa: E402


class AdminTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.admin = auth.authenticate(self.conn, "admin", "demo1234")
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_list_users(self):
        users = service.list_users(self.conn)
        self.assertEqual(len(users), 4)
        self.assertTrue(any(u["username"] == "admin" for u in users))

    def test_create_user_with_scope(self):
        user = service.create_user_admin(self.conn, {
            "username": "lisi", "name": "李四", "role": "accountant",
            "password": "Passw0rd!", "entityIds": ["E-001"],
        }, self.admin)
        self.assertEqual(user["entityIds"], ["E-001"])
        login = auth.authenticate(self.conn, "lisi", "Passw0rd!")
        self.assertEqual(login["entityIds"], ["E-001"])

    def test_scoped_user_cannot_import_other_entity(self):
        service.set_user_entities(self.conn, self.accountant["id"], ["E-001"], self.admin)
        scoped = auth.authenticate(self.conn, "chenke", "demo1234")
        rows = service.parse_exposure_csv(
            "主体,单据号,描述,类型,风险,币种,金额,单位,标的,到期日,是否极可能\n"
            "集团本部,SO-SCOPE-1,测试,极可能发生的预期交易,外汇风险,USD,100000,,USD/CNY,2027-06-30,是\n"
        )
        with self.assertRaises(ValueError):
            service.import_exposures(self.conn, rows, scoped)
        preview = previews.preview_exposures(self.conn, (
            "主体,单据号,描述,类型,风险,币种,金额,单位,标的,到期日,是否极可能\n"
            "集团本部,SO-SCOPE-1,测试,极可能发生的预期交易,外汇风险,USD,100000,,USD/CNY,2027-06-30,是\n"
        ), scoped)
        self.assertTrue(preview["errors"])

    def test_duplicate_username(self):
        with self.assertRaises(ValueError):
            service.create_user_admin(self.conn, {
                "username": "chenke", "name": "重复", "role": "accountant",
                "password": "Passw0rd!",
            }, self.admin)

    def test_cannot_disable_self(self):
        with self.assertRaises(ValueError):
            service.set_user_active(self.conn, self.admin["id"], False, self.admin)

    def test_reset_password_kills_session(self):
        token = auth.issue_token(self.conn, self.accountant)
        self.assertIsNotNone(auth.resolve(self.conn, token))
        service.reset_user_password(self.conn, self.accountant["id"], "NewPassw0rd!", self.admin)
        self.assertIsNone(auth.resolve(self.conn, token))

    def test_create_entity(self):
        entity = service.create_entity(self.conn, {"name": "华南子公司", "currency": "CNY"}, self.admin)
        self.assertEqual(entity["id"], "E-003")
        self.assertEqual(len(service.list_entities(self.conn)), 3)

    def test_scope_filters_bootstrap(self):
        service.create_user_admin(self.conn, {
            "username": "scoped", "name": "受限会计", "role": "accountant",
            "password": "Passw0rd!", "entityIds": ["E-001"],
        }, self.admin)
        user = auth.authenticate(self.conn, "scoped", "Passw0rd!")
        data = service.bootstrap(self.conn, user)
        entity_ids = {r["entity"] for r in data["relations"]}
        self.assertEqual(entity_ids, {"华东制造有限公司"})

    def test_scoped_closing_and_alerts(self):
        service.create_user_admin(self.conn, {
            "username": "scoped2", "name": "受限会计", "role": "accountant",
            "password": "Passw0rd!", "entityIds": ["E-001"],
        }, self.admin)
        user = auth.authenticate(self.conn, "scoped2", "Passw0rd!")
        data = service.bootstrap(self.conn, user)
        self.assertTrue(all(a["relationId"] in {"H-2026-031", "H-2026-007", "H-2026-042"} for a in data["alerts"]))
        self.assertEqual(len(data["closing"]["checks"]), 7)

    def test_admin_sees_all(self):
        data = service.bootstrap(self.conn, self.admin)
        self.assertEqual(len(data["relations"]), 5)


if __name__ == "__main__":
    unittest.main()
