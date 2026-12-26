"""情景预警处理报表导出测试。"""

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

from server import alert_export, db  # noqa: E402


class AlertExportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_xlsx_alert_report(self):
        from openpyxl import load_workbook

        payload = alert_export.xlsx(self.conn)
        self.assertEqual(payload[:2], b"PK")
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(payload)))
        wb = load_workbook(io.BytesIO(payload))
        self.assertIn("预警清单", wb.sheetnames)
        self.assertEqual(wb["封面"]["A1"].value, "情景压力预警处理报表")

    def test_docx_alert_report(self):
        from docx import Document

        payload = alert_export.docx(self.conn)
        self.assertEqual(payload[:2], b"PK")
        doc = Document(io.BytesIO(payload))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("情景压力预警处理报表", text)


if __name__ == "__main__":
    unittest.main()
