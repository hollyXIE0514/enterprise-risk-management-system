"""附件测试。"""

from __future__ import annotations

import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import attachments, auth, db  # noqa: E402


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_add_list_get(self):
        content = base64.b64encode(b"contract pdf bytes").decode()
        item = attachments.add(self.conn, "relation", "H-2026-031", "合同.pdf",
                               "application/pdf", content, self.user)
        self.assertIn("id", item)
        listed = attachments.list_for(self.conn, "relation", "H-2026-031")
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["filename"], "合同.pdf")
        got = attachments.get(self.conn, item["id"])
        self.assertEqual(got["data"], b"contract pdf bytes")

    def test_category_versions_and_final(self):
        content = base64.b64encode(b"memo v1").decode()
        first = attachments.add(self.conn, "relation", "H-2026-031", "备忘录.pdf",
                                "application/pdf", content, self.user, category="memo")
        second = attachments.add(self.conn, "relation", "H-2026-031", "备忘录-签字.pdf",
                                 "application/pdf", content, self.user, category="memo", is_final=True)
        self.assertEqual(first["version"], 1)
        self.assertEqual(second["version"], 2)
        listed = attachments.list_for(self.conn, "relation", "H-2026-031")
        self.assertTrue(listed[0]["isFinal"])
        self.assertEqual(listed[0]["version"], 2)

        attachments.set_final(self.conn, first["id"], self.user)
        listed = attachments.list_for(self.conn, "relation", "H-2026-031")
        finals = [a for a in listed if a["isFinal"]]
        self.assertEqual(len(finals), 1)
        self.assertEqual(finals[0]["id"], first["id"])

    def test_invalid_category(self):
        content = base64.b64encode(b"x").decode()
        with self.assertRaises(ValueError):
            attachments.add(self.conn, "relation", "H-2026-031", "x.pdf", "application/pdf",
                            content, self.user, category="unknown")

    def test_invalid_base64(self):
        with self.assertRaises(ValueError):
            attachments.add(self.conn, "relation", "H-2026-031", "x.pdf", "application/pdf", "!!!", self.user)

    def test_unknown_relation(self):
        content = base64.b64encode(b"x").decode()
        with self.assertRaises(ValueError):
            attachments.add(self.conn, "relation", "H-9999", "x.pdf", "application/pdf", content, self.user)


if __name__ == "__main__":
    unittest.main()
