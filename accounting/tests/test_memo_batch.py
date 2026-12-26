"""批量备忘录测试。"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, documents  # noqa: E402


class MemoBatchTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_batch_manifest_and_files(self):
        batch = documents.memo_batch(self.conn)
        self.assertEqual(batch["summary"]["total"], 5)
        self.assertGreaterEqual(batch["summary"]["ok"], 4)

    def test_batch_zip_contains_markdown_word_and_manifest(self):
        payload = documents.memo_batch_zip(self.conn)
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            names = zf.namelist()
            self.assertIn("manifest.json", names)
            self.assertTrue(any(n.endswith(".md") for n in names))
            self.assertTrue(any(n.endswith(".docx") for n in names))
            manifest = json.loads(zf.read("manifest.json"))
            self.assertEqual(manifest["summary"]["total"], 5)


if __name__ == "__main__":
    unittest.main()
