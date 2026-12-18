"""登录、会话与审批流程测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class AuthTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_seeded_login(self):
        user = auth.authenticate(self.conn, "chenke", "demo1234")
        self.assertIsNotNone(user)
        self.assertEqual(user["role"], "accountant")
        self.assertIsNone(auth.authenticate(self.conn, "chenke", "wrong"))
        self.assertIsNone(auth.authenticate(self.conn, "nobody", "demo1234"))

    def test_token_lifecycle(self):
        user = auth.authenticate(self.conn, "wangmin", "demo1234")
        token = auth.issue_token(self.conn, user)
        resolved = auth.resolve(self.conn, token)
        self.assertEqual(resolved["username"], "wangmin")
        auth.revoke(self.conn, token)
        self.assertIsNone(auth.resolve(self.conn, token))
        self.assertIsNone(auth.resolve(self.conn, "not-a-token"))

    def test_password_hash_is_salted(self):
        h1, s1 = auth.hash_password("demo1234")
        h2, s2 = auth.hash_password("demo1234")
        self.assertNotEqual(s1, s2)
        self.assertNotEqual(h1, h2)
        self.assertTrue(auth.verify_password("demo1234", h1, s1))


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _pending_relation(self):
        created = service.create_relation(
            self.conn,
            {"exposureId": "EXP-2026-005", "type": "远期", "notional": 2400000, "rate": "7.0850"},
            actor="陈可",
        )
        self.conn.execute(
            "UPDATE valuation SET instrument_fv = 1000, hedged_pv = -900 WHERE relation_id = ?",
            (created["id"],),
        )
        self.conn.commit()
        return created["id"]

    def test_pending_blocks_entries_and_tests(self):
        relation_id = self._pending_relation()
        pending = service.get_relation(self.conn, relation_id)
        self.assertEqual(pending["status"], "pending")
        self.assertEqual(pending["entries"], [])
        with self.assertRaises(ValueError):
            service.run_test(self.conn, relation_id)

    def test_approve_activates(self):
        relation_id = self._pending_relation()
        approved = service.approve(self.conn, relation_id, self.reviewer, "approved", "同意指定")
        self.assertEqual(approved["status"], "active")
        self.assertEqual(approved["docStatus"], "已复核")
        self.assertEqual(len(approved["entries"]), 1)

        row = self.conn.execute(
            "SELECT * FROM approval WHERE object_id = ?", (relation_id,)
        ).fetchone()
        self.assertEqual(row["decision"], "approved")
        self.assertEqual(row["approver"], "wangmin")

    def test_reject_returns_to_draft(self):
        relation_id = self._pending_relation()
        rejected = service.approve(self.conn, relation_id, self.reviewer, "rejected", "原因分析不充分")
        self.assertEqual(rejected["status"], "draft")
        self.assertEqual(rejected["docStatus"], "草稿")

    def test_cannot_approve_twice(self):
        relation_id = self._pending_relation()
        service.approve(self.conn, relation_id, self.reviewer, "approved")
        with self.assertRaises(ValueError):
            service.approve(self.conn, relation_id, self.reviewer, "approved")

    def test_invalid_decision(self):
        relation_id = self._pending_relation()
        with self.assertRaises(ValueError):
            service.approve(self.conn, relation_id, self.reviewer, "ok")


if __name__ == "__main__":
    unittest.main()
