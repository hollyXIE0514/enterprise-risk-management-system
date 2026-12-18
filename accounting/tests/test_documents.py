"""文档生成与数值校验测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from io import BytesIO

from docx import Document

from server import auth, db, documents, service, tools  # noqa: E402


class DocumentTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_generate_and_validate(self):
        doc = documents.build_memo(self.conn, "H-2026-031")
        self.assertTrue(doc["validation"]["passed"])
        self.assertIn("30,000.00", doc["markdown"])
        self.assertIn("1,000.00", doc["markdown"])
        self.assertIn("96.77%", doc["markdown"])
        self.assertEqual(len(doc["json"]["sections"]), 5)

    def test_fair_value_document(self):
        doc = documents.build_memo(self.conn, "H-2026-042")
        self.assertTrue(doc["validation"]["passed"])
        self.assertIn("-70,000.00", doc["markdown"])

    def test_tampered_document_fails(self):
        doc = documents.build_memo(self.conn, "H-2026-031")
        allowed = set(doc["json"]["numbers"].values())
        tampered = doc["markdown"].replace("30,000.00", "30,001.00")
        result = documents.validate_markdown(tampered, allowed, ["30,000.00"])
        self.assertFalse(result["passed"])
        self.assertTrue(result["unknown"])

    def test_missing_number_detected(self):
        allowed = {"1.00"}
        result = documents.validate_markdown("没有任何金额", allowed, ["1.00"])
        self.assertFalse(result["passed"])
        self.assertEqual(result["missing"], ["1.00"])

    def test_memo_docx(self):
        payload = documents.build_memo_docx(self.conn, "H-2026-031")
        self.assertTrue(payload.startswith(b"PK"))
        doc = Document(BytesIO(payload))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("H-2026-031", text)
        self.assertIn("套期关系指定备忘录", text)

    def test_tool_registered(self):
        names = {t["name"] for t in tools.list_tools()}
        self.assertIn("generate_memo", names)
        result = tools.execute(self.conn, "generate_memo", {"id": "H-2026-031"}, self.user)
        self.assertTrue(result["result"]["validation"]["passed"])
        self.assertTrue(result["reviewRequired"])


if __name__ == "__main__":
    unittest.main()
