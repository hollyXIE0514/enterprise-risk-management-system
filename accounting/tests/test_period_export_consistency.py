"""R2-04: JSON, Word and Excel must describe the same selected period."""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from docx import Document  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from server import auth, db, disclosure_export, service  # noqa: E402

ADMIN = {"username": "admin", "name": "管理员", "role": "admin"}
ACTIVE = ["H-2026-031", "H-2026-018", "H-2026-042", "H-2026-007"]


class PeriodExportConsistencyTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")
        service.review_document(self.conn, "H-2026-042", self.reviewer)
        for rid in ACTIVE:
            service.generate_entries(self.conn, rid, self.accountant)
            service.review_entries(self.conn, rid, self.reviewer)
        for rid in ACTIVE:
            self.conn.execute("UPDATE valuation SET as_of = '2026-08-15' WHERE relation_id = ?", (rid,))
            self.conn.execute("UPDATE effectiveness_test SET test_date = '2026-08-15' WHERE relation_id = ?", (rid,))
            self.conn.execute("UPDATE journal_entry SET period = '2026-08', entry_date = '2026-08-15' WHERE relation_id = ?", (rid,))
            self.conn.execute("UPDATE reserve_ledger SET period = '2026-08' WHERE relation_id = ?", (rid,))
        self.conn.commit()
        self._window("2026-07-01", "2026-08-31", "2026 年 7 月至 8 月")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _window(self, start, end, label):
        service.set_reporting_period(self.conn, {
            "periodStart": start, "periodEnd": end, "period": label,
        }, ADMIN)

    def _excel(self):
        wb = load_workbook(io.BytesIO(disclosure_export.xlsx(self.conn)), data_only=True)
        relations = [row[0] for row in wb["套期关系"].iter_rows(min_row=2, values_only=True)]
        reserves = [row[2] for row in wb["储备滚动"].iter_rows(min_row=2, values_only=True)]
        d05 = None
        for row in wb["披露数据"].iter_rows(min_row=2, values_only=True):
            if row[0] == "套期工具期末公允价值":
                d05 = (row[3], row[4])
        return relations, reserves, d05

    def _word(self):
        doc = Document(io.BytesIO(disclosure_export.docx(self.conn)))
        rel_table = next(t for t in doc.tables if "关系" in t.rows[0].cells[0].text)
        return [row.cells[0].text for row in rel_table.rows[1:]]

    def test_full_window_json_word_excel_share_relations_and_d05(self):
        package = service.audit_package(self.conn, "period")
        ids = [item["relationId"] for item in package["relations"]]
        self.assertEqual(len(ids), 4)
        excel_ids, reserves, d05 = self._excel()
        self.assertEqual(excel_ids, ids)
        self.assertEqual(len(reserves), sum(1 for item in package["relations"] if item["relation"].get("reserveRoll")))
        self.assertTrue(reserves)
        self.assertTrue(all(month == "2026-08" for month in reserves))
        self.assertTrue(all(any(rid in cell for rid in ids) for cell in self._word()))
        d05_pkg = next(x for x in package["disclosure"] if x.get("code") == "D-05")
        self.assertAlmostEqual(d05[0], d05_pkg["value"])
        self.assertAlmostEqual(d05_pkg["value"], sum(abs(i["relation"]["valuation"]["instrumentFV"])
                                                       for i in package["relations"]))

    def test_no_current_activity_exports_no_relation_or_reserve_rows(self):
        for start, end, label in [("2026-08-20", "2026-08-31", "8 月 20 日至 31 日"),
                                  ("2026-09-01", "2026-09-30", "9 月")]:
            self._window(start, end, label)
            package = service.audit_package(self.conn, "period")
            self.assertEqual(package["relations"], [])
            d05 = next(x for x in package["disclosure"] if x.get("code") == "D-05")
            self.assertEqual(d05["value"], 0)
            self.assertIn("本期无主估值关系", d05["source"])
            excel_ids, reserves, excel_d05 = self._excel()
            self.assertEqual(excel_ids, [])
            self.assertEqual(reserves, [])
            self.assertEqual(excel_d05[0], 0)
            self.assertEqual(self._word(), [])

    def test_closed_period_export_is_stable_after_later_changes(self):
        service.close_period(self.conn, self.reviewer)
        before = service.audit_package(self.conn, "period")
        before_ids = [item["relationId"] for item in before["relations"]]
        before_d05 = next(x for x in before["disclosure"] if x.get("code") == "D-05")["value"]
        # Change a later (open) month, then re-export the closed July–August period.
        self._window("2026-09-01", "2026-09-30", "9 月")
        service.import_valuations(self.conn, [{
            "relation_id": "H-2026-031", "as_of": __import__("datetime").date(2026, 9, 15),
            "instrument_fv": __import__("decimal").Decimal("123"), "hedged_pv": __import__("decimal").Decimal("456"),
            "spot": None, "source": "R2-04-test",
        }], self.accountant)
        self.conn.execute("UPDATE valuation SET is_primary = 0 WHERE relation_id = 'H-2026-031'")
        self.conn.execute(
            "UPDATE valuation SET is_primary = 1 WHERE relation_id = 'H-2026-031' AND as_of = '2026-09-15'"
        )
        self.conn.commit()
        self._window("2026-07-01", "2026-08-31", "2026 年 7 月至 8 月")
        after = service.audit_package(self.conn, "period")
        import json, zipfile
        z = zipfile.ZipFile(io.BytesIO(service.audit_zip(self.conn, "period")))
        self.assertEqual(json.loads(z.read("period-audit.json")), after)
        self.assertEqual([item["relationId"] for item in after["relations"]], before_ids)
        self.assertEqual(next(x for x in after["disclosure"] if x.get("code") == "D-05")["value"], before_d05)
        self.assertEqual(after["packageHash"], before["packageHash"])
        excel_ids, reserves, _ = self._excel()
        self.assertEqual(excel_ids, before_ids)
        self.assertEqual(len(reserves), sum(1 for item in before["relations"] if item["relation"].get("reserveRoll")))


if __name__ == "__main__":
    unittest.main()
