"""凭证导出测试：只导已复核、编码为空提示、按期间批量。"""

from __future__ import annotations

import csv
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class ExportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _rows(self, text):
        return list(csv.reader(io.StringIO(text)))

    def test_draft_excluded(self):
        service.generate_entries(self.conn, "H-2026-031", self.accountant)
        text, warnings, count = service.export_entries_csv(self.conn, relation_id="H-2026-031")
        rows = self._rows(text)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "凭证号")
        self.assertEqual(count, 0)

    def test_reviewed_exported(self):
        service.generate_entries(self.conn, "H-2026-031", self.accountant)
        service.review_entries(self.conn, "H-2026-031", self.reviewer)
        text, warnings, count = service.export_entries_csv(self.conn, relation_id="H-2026-031")
        rows = self._rows(text)
        self.assertEqual(count, 3)
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[1][4], "H-2026-031")
        self.assertEqual(warnings, 3)
        debit = sum(float(r[7]) for r in rows[1:])
        credit = sum(float(r[8]) for r in rows[1:])
        self.assertAlmostEqual(debit, credit)

    def test_period_batch(self):
        for rid in ("H-2026-031", "H-2026-018"):
            service.generate_entries(self.conn, rid, self.accountant)
            service.review_entries(self.conn, rid, self.reviewer)
        text, warnings, count = service.export_entries_csv(self.conn, period="2026-12")
        rows = self._rows(text)
        relations = {r[4] for r in rows[1:]}
        self.assertEqual(relations, {"H-2026-031", "H-2026-018"})
        self.assertEqual(count, 6)

    def test_header_fields(self):
        service.generate_entries(self.conn, "H-2026-031", self.accountant)
        service.review_entries(self.conn, "H-2026-031", self.reviewer)
        text, _, _ = service.export_entries_csv(self.conn, relation_id="H-2026-031")
        header = self._rows(text)[0]
        self.assertEqual(header, ["凭证号", "日期", "期间", "摘要", "关系编号", "科目编码", "科目名称", "借方", "贷方"])


if __name__ == "__main__":
    unittest.main()
