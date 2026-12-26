"""凭证回写总账测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from unittest.mock import patch  # noqa: E402

from server import auth, db, gl_post, service  # noqa: E402


class GLPostTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _reviewed(self):
        service.generate_entries(self.conn, "H-2026-031", self.accountant)
        service.review_entries(self.conn, "H-2026-031", self.reviewer)

    def test_create_and_confirm(self):
        self._reviewed()
        batch = gl_post.create_batch(self.conn, "2026-12", self.accountant)
        self.assertEqual(batch["status"], "exported")
        self.assertIn("记-01", batch["csv"])
        self.assertIn("其他综合收益", batch["csv"])

        result = gl_post.confirm_batch(self.conn, batch["id"], self.accountant)
        self.assertEqual(result["status"], "posted")
        statuses = {r[0] for r in self.conn.execute(
            "SELECT status FROM journal_entry WHERE relation_id = 'H-2026-031' AND entry_type = 'period'"
        ).fetchall()}
        self.assertEqual(statuses, {"posted"})

    def test_no_reviewed_entries(self):
        with self.assertRaises(ValueError):
            gl_post.create_batch(self.conn, "2026-12", self.accountant)

    def test_fail_allows_retry(self):
        self._reviewed()
        batch = gl_post.create_batch(self.conn, "2026-12", self.accountant)
        gl_post.fail_batch(self.conn, batch["id"], "科目不符", self.accountant)
        again = gl_post.create_batch(self.conn, "2026-12", self.accountant)
        self.assertNotEqual(batch["id"], again["id"])

    def test_retry_failed_batch_reuses_same_batch(self):
        self._reviewed()
        batch = gl_post.create_batch(self.conn, "2026-12", self.accountant)
        gl_post.fail_batch(self.conn, batch["id"], "科目不符", self.accountant)
        retried = gl_post.retry_batch(self.conn, batch["id"], self.accountant)
        self.assertEqual(retried["id"], batch["id"])
        self.assertEqual(retried["status"], "exported")

    def test_retry_failed_batch_is_rejected_when_newer_batch_reserved_same_entries(self):
        self._reviewed()
        with patch.object(gl_post, "_push", return_value=(False, "等待总账确认")) as push:
            first = gl_post.create_batch(self.conn, "2026-12", self.accountant)
            gl_post.fail_batch(self.conn, first["id"], "退回", self.accountant)
            second = gl_post.create_batch(self.conn, "2026-12", self.accountant)
            calls = push.call_count
            with self.assertRaises(ValueError):
                gl_post.retry_batch(self.conn, first["id"], self.accountant)
            self.assertEqual(push.call_count, calls)
            self.assertEqual(self.conn.execute(
                "SELECT status FROM gl_posting_batch WHERE id = ?", (second["id"],)).fetchone()[0], "exported")

    def test_confirm_is_single_use(self):
        self._reviewed()
        batch = gl_post.create_batch(self.conn, "2026-12", self.accountant)
        gl_post.confirm_batch(self.conn, batch["id"], self.accountant)
        with self.assertRaises(ValueError):
            gl_post.confirm_batch(self.conn, batch["id"], self.accountant)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM journal_entry WHERE relation_id = 'H-2026-031' AND status = 'posted'"
        ).fetchone()[0], 1)

    def test_confirm_rejects_batch_when_voucher_is_reserved_elsewhere(self):
        self._reviewed()
        with patch.object(gl_post, "_push", return_value=(False, "等待")):
            first = gl_post.create_batch(self.conn, "2026-12", self.accountant)
            gl_post.fail_batch(self.conn, first["id"], "退回", self.accountant)
            second = gl_post.create_batch(self.conn, "2026-12", self.accountant)
        # A stale/manual state must still be rejected on confirm.
        self.conn.execute("UPDATE gl_posting_batch SET status = 'exported' WHERE id = ?", (first["id"],))
        self.conn.commit()
        with self.assertRaises(ValueError):
            gl_post.confirm_batch(self.conn, first["id"], self.accountant)
        self.assertEqual(self.conn.execute(
            "SELECT status FROM gl_posting_batch WHERE id = ?", (second["id"],)).fetchone()[0], "exported")

    def test_download_csv(self):
        self._reviewed()
        batch = gl_post.create_batch(self.conn, "2026-12", self.accountant)
        filename, text = gl_post.get_csv(self.conn, batch["id"])
        self.assertTrue(filename.endswith(".csv"))
        self.assertIn("凭证号", text)


if __name__ == "__main__":
    unittest.main()
