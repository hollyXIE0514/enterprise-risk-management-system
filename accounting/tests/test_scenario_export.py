"""情景分析结果导出测试。"""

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

from server import db, scenario_export  # noqa: E402


class ScenarioExportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_relationship_scenario_xlsx(self):
        from openpyxl import load_workbook

        payload = scenario_export.xlsx(self.conn, {"code": "stress"})
        self.assertEqual(payload[:2], b"PK")
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(payload)))
        wb = load_workbook(io.BytesIO(payload))
        self.assertIn("汇总", wb.sheetnames)
        self.assertIn("按关系", wb.sheetnames)

    def test_group_scenario_xlsx(self):
        from openpyxl import load_workbook

        payload = scenario_export.group_xlsx(self.conn, {"fx": 0.03, "commodity": -0.05, "rateBps": 50})
        wb = load_workbook(io.BytesIO(payload))
        for name in ("封面", "集团汇总", "按主体", "预警"):
            self.assertIn(name, wb.sheetnames)

    def test_group_scenario_docx(self):
        from docx import Document

        payload = scenario_export.group_docx(self.conn, {"code": "stress"})
        doc = Document(io.BytesIO(payload))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("集团情景压力测试", text)


if __name__ == "__main__":
    unittest.main()
