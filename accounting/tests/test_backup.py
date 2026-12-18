"""备份脚本测试。"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import backup  # noqa: E402
from server import db  # noqa: E402


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "haa.db")
        conn = db.init(self.db_path)
        conn.close()
        self.out = os.path.join(self.tmp, "backups")

    def tearDown(self):
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_backup_and_integrity(self):
        target = backup.backup(self.db_path, self.out, keep_days=7)
        self.assertTrue(target.exists())
        conn = sqlite3.connect(target)
        self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 5)
        conn.close()

    def test_prune_old_backups(self):
        old = Path(self.out) / "haa-20200101-000000.db"
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_bytes(b"old")
        ten_days = time.time() - 10 * 86400
        os.utime(old, (ten_days, ten_days))

        target = backup.backup(self.db_path, self.out, keep_days=7)
        self.assertTrue(target.exists())
        self.assertFalse(old.exists())

    def test_missing_database(self):
        with self.assertRaises(FileNotFoundError):
            backup.backup(os.path.join(self.tmp, "nope.db"), self.out)


if __name__ == "__main__":
    unittest.main()
