"""可替换数据集导入测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import load_dataset  # noqa: E402
from server import db  # noqa: E402


class DatasetTests(unittest.TestCase):
    def test_load_complete_demo_dataset(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            code = load_dataset.main(["--db", path, "--complete"])
            self.assertEqual(code, 0)
            conn = db.connect(path)
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 3)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM upstream_bundle").fetchone()[0], 9)
                meta = db.app_meta(conn, "dataset")
                self.assertEqual(meta["dataset_id"], "DEMO-2026-12")
                status = set(r[0] for r in conn.execute("SELECT status FROM hedge_relation").fetchall())
                self.assertEqual(status, {"active"})
            finally:
                conn.close()
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
