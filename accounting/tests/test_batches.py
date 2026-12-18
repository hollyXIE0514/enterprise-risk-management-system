"""导入批次与回滚测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, batches, db, service  # noqa: E402

EXPOSURE_HEADER = "主体,单据号,描述,类型,风险,币种,金额,单位,标的,到期日,是否极可能"


class BatchTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_exposure_import_rollback(self):
        rows = service.parse_exposure_csv(
            EXPOSURE_HEADER + "\n华东制造有限公司,SO-BATCH-1,测试敞口,极可能发生的预期交易,外汇风险,USD,100000,,USD/CNY,2027-06-30,是\n"
        )
        result = service.import_exposures(self.conn, rows, self.user)
        self.assertIn("batchId", result)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM exposure").fetchone()[0], 8)

        batches.rollback(self.conn, result["batchId"], self.user)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM exposure").fetchone()[0], 7)
        self.assertEqual(
            self.conn.execute("SELECT status FROM import_batch WHERE id = ?", (result["batchId"],)).fetchone()[0],
            "rolled_back",
        )

    def test_update_rollback_restores_original(self):
        before = float(self.conn.execute("SELECT notional FROM exposure WHERE ref = 'PO-3312'").fetchone()[0])
        rows = service.parse_exposure_csv(
            EXPOSURE_HEADER + "\n华东制造有限公司,PO-3312,欧元设备采购付款,极可能发生的预期交易,外汇风险,EUR,999999,,EUR/CNY,2027-02-28,是\n"
        )
        result = service.import_exposures(self.conn, rows, self.user)
        after = float(self.conn.execute("SELECT notional FROM exposure WHERE ref = 'PO-3312'").fetchone()[0])
        self.assertEqual(after, 999999.0)

        batches.rollback(self.conn, result["batchId"], self.user)
        restored = float(self.conn.execute("SELECT notional FROM exposure WHERE ref = 'PO-3312'").fetchone()[0])
        self.assertEqual(restored, before)

    def test_gl_import_rollback(self):
        from decimal import Decimal

        rows = [{"period": "2026-12", "code": "1101", "name": "衍生工具",
                 "opening": Decimal("0"), "debit": Decimal("1000"), "credit": Decimal("0"),
                 "closing": Decimal("1000")}]
        result = service.import_gl(self.conn, "2026-12", rows, self.user)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM gl_balance").fetchone()[0], 1)
        batches.rollback(self.conn, result["batchId"], self.user)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM gl_balance").fetchone()[0], 0)

    def test_record_serializes_decimal(self):
        from decimal import Decimal

        batch_id = batches.record(
            self.conn, "exposure", self.user, {}, [],
            [{"table": "exposure", "row": {"id": "EXP-T", "notional": Decimal("1200000.00")}}],
        )
        raw = self.conn.execute("SELECT undo_json FROM import_batch WHERE id = ?", (batch_id,)).fetchone()[0]
        self.assertIn("1200000.00", raw)

    def test_double_rollback_rejected(self):
        rows = service.parse_exposure_csv(
            EXPOSURE_HEADER + "\n华东制造有限公司,SO-BATCH-2,测试敞口,极可能发生的预期交易,外汇风险,USD,100000,,USD/CNY,2027-06-30,是\n"
        )
        result = service.import_exposures(self.conn, rows, self.user)
        batches.rollback(self.conn, result["batchId"], self.user)
        with self.assertRaises(ValueError):
            batches.rollback(self.conn, result["batchId"], self.user)


if __name__ == "__main__":
    unittest.main()
