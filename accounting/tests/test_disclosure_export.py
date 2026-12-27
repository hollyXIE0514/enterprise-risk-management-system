"""披露报告 Excel/Word 导出测试。"""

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

from server import db, disclosure_export  # noqa: E402


class DisclosureExportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_xlsx_contains_expected_sheets(self):
        from openpyxl import load_workbook

        payload = disclosure_export.xlsx(self.conn)
        self.assertEqual(payload[:2], b"PK")
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(payload)))
        wb = load_workbook(io.BytesIO(payload))
        self.assertIn("披露数据", wb.sheetnames)
        self.assertIn("套期关系", wb.sheetnames)
        self.assertIn("储备滚动", wb.sheetnames)
        self.assertEqual(wb["封面"]["A1"].value, "套期会计披露报告")

    def test_docx_contains_title_and_sections(self):
        from docx import Document

        payload = disclosure_export.docx(self.conn)
        self.assertEqual(payload[:2], b"PK")
        doc = Document(io.BytesIO(payload))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("套期会计披露报告", text)
        self.assertIn("披露数据", text)
        self.assertIn("储备滚动", text)


if __name__ == "__main__":
    unittest.main()
