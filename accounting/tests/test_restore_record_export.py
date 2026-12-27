"""恢复记录导出测试。"""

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

from server import auth, db, restore_record_export, service  # noqa: E402


class RestoreRecordExportTests(unittest.TestCase):
    def setUp(self):
        fd, source_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        fd, target_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.source = db.init(source_path)
        self.target = db.init(target_path, demo=False, admin_password="demo1234")
        self.source_path, self.target_path = source_path, target_path
        source_user = auth.authenticate(self.source, "chenke", "demo1234")
        target_user = auth.authenticate(self.target, "admin", "demo1234")
        package = service.audit_package(self.source, "period", source_user)
        service.restore_audit_package(self.target, package, target_user, apply=True)

    def tearDown(self):
        self.source.close()
        self.target.close()
        os.unlink(self.source_path)
        os.unlink(self.target_path)

    def test_restore_records_list_and_xlsx(self):
        from openpyxl import load_workbook

        records = service.audit_restore_records(self.target)
        self.assertTrue(records)
        payload = restore_record_export.xlsx(self.target)
        self.assertEqual(payload[:2], b"PK")
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(payload)))
        wb = load_workbook(io.BytesIO(payload))
        self.assertIn("恢复记录", wb.sheetnames)

    def test_restore_record_filters(self):
        records = service.audit_restore_records(self.target, period="2026-12")
        self.assertTrue(records)
        self.assertEqual(service.audit_restore_records(self.target, period="2099-01"), [])
        self.assertEqual(service.audit_restore_records(self.target, created_by="无人"), [])

    def test_restore_records_docx(self):
        from docx import Document

        payload = restore_record_export.docx(self.target)
        doc = Document(io.BytesIO(payload))
        body = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("审计包恢复记录", body)


if __name__ == "__main__":
    unittest.main()
