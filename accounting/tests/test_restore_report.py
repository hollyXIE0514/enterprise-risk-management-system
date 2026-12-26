"""审计包恢复报告测试。"""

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

from server import audit_restore_report, auth, db, service  # noqa: E402


class RestoreReportTests(unittest.TestCase):
    def setUp(self):
        fd, self.source_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        fd, self.target_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.source = db.init(self.source_path)
        self.target = db.init(self.target_path, demo=False, admin_password="demo1234")
        source_user = auth.authenticate(self.source, "chenke", "demo1234")
        self.target_user = auth.authenticate(self.target, "admin", "demo1234")
        payload = service.audit_zip(self.source, "period", source_user)
        imported = service.import_audit_package(self.target, payload, "period.zip", self.target_user)
        self.archive_id = imported["archiveId"]
        service.restore_audit_archive(self.target, self.archive_id, self.target_user, apply=True)

    def tearDown(self):
        self.source.close()
        self.target.close()
        os.unlink(self.source_path)
        os.unlink(self.target_path)

    def test_xlsx_restore_report(self):
        from openpyxl import load_workbook

        payload = audit_restore_report.xlsx(self.target, self.archive_id, self.target_user)
        self.assertEqual(payload[:2], b"PK")
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(payload)))
        wb = load_workbook(io.BytesIO(payload))
        self.assertIn("恢复记录", wb.sheetnames)
        self.assertIn("恢复预览", wb.sheetnames)

    def test_docx_restore_report(self):
        from docx import Document

        payload = audit_restore_report.docx(self.target, self.archive_id, self.target_user)
        doc = Document(io.BytesIO(payload))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("审计包恢复报告", text)


if __name__ == "__main__":
    unittest.main()
