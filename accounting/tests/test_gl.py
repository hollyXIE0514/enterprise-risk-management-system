"""总账对账测试：导入、匹配、差异、关账联动。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402

HEADER = "期间,科目编码,科目名称,期初余额,本期借方,本期贷方,期末余额"

MATCHED = [
    ("衍生金融工具", 0, 1789000, 0, 1789000),
    ("其他综合收益——现金流量套期储备", 0, 0, 588000, -588000),
    ("投资收益——套期无效部分", 0, 0, 21000, -21000),
    ("公允价值变动损益", 0, 1250000, 1180000, 70000),
    ("存货", 0, 0, 1250000, -1250000),
]


def build_csv(rows) -> str:
    lines = [HEADER]
    for name, opening, debit, credit, closing in rows:
        lines.append(f"2026-12,,{name},{opening},{debit},{credit},{closing}")
    return "\n".join(lines) + "\n"


class GlReconcileTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")
        service.review_document(self.conn, "H-2026-042", self.reviewer)
        for rid in ("H-2026-031", "H-2026-018", "H-2026-042", "H-2026-007"):
            service.generate_entries(self.conn, rid, self.accountant)
            service.review_entries(self.conn, rid, self.reviewer)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_parse_and_import(self):
        rows = service.parse_gl_csv(build_csv(MATCHED))
        self.assertEqual(len(rows), 5)
        result = service.import_gl(self.conn, "2026-12", rows, self.accountant)
        self.assertTrue(result["imported"])
        self.assertTrue(result["balanced"])
        self.assertEqual(result["summary"]["matched"], 5)
        self.assertEqual(result["summary"]["diff"], 0)

    def test_difference_detected(self):
        rows = list(MATCHED)
        rows[0] = ("衍生金融工具", 0, 1789000, 0, 1789001)
        parsed = service.parse_gl_csv(build_csv(rows))
        result = service.import_gl(self.conn, "2026-12", parsed, self.accountant)
        self.assertFalse(result["balanced"])
        self.assertEqual(result["summary"]["diff"], 1)

        checklist = service.closing_checklist(self.conn)
        gl = next(c for c in checklist["checks"] if c["code"] == "gl")
        self.assertFalse(gl["passed"])
        self.assertEqual(gl["level"], "block")
        self.assertEqual(checklist["status"], "blocked")

    def test_missing_gl_account(self):
        rows = [r for r in MATCHED if r[0] != "存货"]
        parsed = service.parse_gl_csv(build_csv(rows))
        result = service.import_gl(self.conn, "2026-12", parsed, self.accountant)
        self.assertEqual(result["summary"]["missing"], 1)

    def test_not_imported_is_warning(self):
        checklist = service.closing_checklist(self.conn)
        gl = next(c for c in checklist["checks"] if c["code"] == "gl")
        self.assertFalse(gl["passed"])
        self.assertEqual(gl["level"], "warn")
        self.assertEqual(checklist["status"], "ready")

    def test_bad_header(self):
        with self.assertRaises(ValueError):
            service.parse_gl_csv("期间,科目\n2026-12,存货\n")

    def test_matched_gl_allows_close(self):
        rows = service.parse_gl_csv(build_csv(MATCHED))
        service.import_gl(self.conn, "2026-12", rows, self.accountant)
        checklist = service.closing_checklist(self.conn)
        self.assertEqual(checklist["status"], "ready")
        closed = service.close_period(self.conn, self.reviewer)
        self.assertEqual(closed["status"], "closed")


if __name__ == "__main__":
    unittest.main()
