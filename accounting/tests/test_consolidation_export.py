"""合并报表 Excel/Word 导出测试。"""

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

from server import consolidation_export, db  # noqa: E402


class ConsolidationExportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_xlsx_contains_expected_sheets(self):
        from openpyxl import load_workbook

        payload = consolidation_export.xlsx(self.conn)
        self.assertEqual(payload[:2], b"PK")
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(payload)))
        wb = load_workbook(io.BytesIO(payload))
        for name in ("主体汇总", "合并抵销", "主体抵销明细", "集团净敞口", "外币折算", "套期成本"):
            self.assertIn(name, wb.sheetnames)
        self.assertEqual(wb["封面"]["A1"].value, "套期会计合并报表")

    def test_docx_contains_sections(self):
        from docx import Document

        payload = consolidation_export.docx(self.conn)
        self.assertEqual(payload[:2], b"PK")
        doc = Document(io.BytesIO(payload))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("套期会计合并报表", text)
        self.assertIn("主体汇总", text)
        self.assertIn("合并抵销", text)


if __name__ == "__main__":
    unittest.main()
