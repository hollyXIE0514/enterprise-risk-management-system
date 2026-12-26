"""多币种抵销明细导出测试。"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, elimination_export, service  # noqa: E402


class EliminationExportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")
        service.add_elimination(self.conn, {
            "fromEntityId": "E-001", "toEntityId": "E-002", "effect": "reserve", "amount": 10000,
        }, self.user)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_xlsx_elimination_details(self):
        from openpyxl import load_workbook

        payload = elimination_export.xlsx(self.conn)
        self.assertEqual(payload[:2], b"PK")
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(payload)))
        wb = load_workbook(io.BytesIO(payload))
        for name in ("合并抵销", "主体抵销明细", "内部敞口", "自动建议"):
            self.assertIn(name, wb.sheetnames)

    def test_docx_elimination_details(self):
        from docx import Document

        payload = elimination_export.docx(self.conn)
        doc = Document(io.BytesIO(payload))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("多币种合并抵销明细", text)


if __name__ == "__main__":
    unittest.main()
