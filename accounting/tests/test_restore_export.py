"""恢复差异报告导出测试。"""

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

from server import audit_restore_export, auth, db, service  # noqa: E402


class RestoreExportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")
        payload = service.audit_zip(self.conn, "period", self.user)
        self.archive = service.import_audit_package(self.conn, payload, "period.zip", self.user)
        self.conn.execute("UPDATE hedge_relation SET name = '已修改名称' WHERE id = 'H-2026-031'")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_xlsx_preview_and_diff(self):
        from openpyxl import load_workbook

        payload = audit_restore_export.xlsx(self.conn, self.archive["archiveId"], self.user)
        self.assertEqual(payload[:2], b"PK")
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(payload)))
        wb = load_workbook(io.BytesIO(payload))
        self.assertIn("恢复预览", wb.sheetnames)
        self.assertIn("差异明细", wb.sheetnames)
        self.assertEqual(wb["封面"]["A1"].value, "审计包恢复前差异报告")

    def test_docx_diff_report(self):
        from docx import Document

        payload = audit_restore_export.docx(self.conn, self.archive["archiveId"], self.user)
        self.assertEqual(payload[:2], b"PK")
        doc = Document(io.BytesIO(payload))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("审计包恢复前差异报告", text)
        self.assertIn("差异明细", text)


if __name__ == "__main__":
    unittest.main()
