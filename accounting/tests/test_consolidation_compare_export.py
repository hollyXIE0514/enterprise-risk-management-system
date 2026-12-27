"""合并报表版本差异导出测试。"""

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

from server import auth, consolidation_compare_export, db, service  # noqa: E402


class ConsolidationCompareExportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")
        self.first = service.save_consolidation_report(self.conn, self.user, "初版")
        service.add_elimination(self.conn, {
            "fromEntityId": "E-001", "toEntityId": "E-002", "effect": "reserve", "amount": 10000,
        }, self.user)
        self.second = service.save_consolidation_report(self.conn, self.user, "抵销后")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_xlsx_version_diff(self):
        from openpyxl import load_workbook

        payload = consolidation_compare_export.xlsx(self.conn, self.first["id"], self.second["id"])
        self.assertEqual(payload[:2], b"PK")
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(payload)))
        wb = load_workbook(io.BytesIO(payload))
        for name in ("指标对比", "主体对比", "新增抵销", "删除抵销", "变更抵销"):
            self.assertIn(name, wb.sheetnames)

    def test_docx_version_diff(self):
        from docx import Document

        payload = consolidation_compare_export.docx(self.conn, self.first["id"], self.second["id"])
        doc = Document(io.BytesIO(payload))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("合并报表版本差异", text)


if __name__ == "__main__":
    unittest.main()
