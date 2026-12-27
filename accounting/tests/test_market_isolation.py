"""任务行情隔离与重估保护测试（HAA-05）。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402

ADMIN = {"username": "admin", "name": "管理员", "role": "admin"}


class MarketIsolationTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        if os.path.exists(self.path):
            os.unlink(self.path)

    def _valuation(self, relation_id="H-2026-042"):
        return tuple(self.conn.execute(
            "SELECT as_of, instrument_fv, hedged_pv FROM valuation WHERE relation_id = ? AND is_primary = 1",
            (relation_id,),
        ).fetchone())

    def test_missing_market_does_not_change_valuation(self):
        self.conn.execute("DELETE FROM market_data")
        self.conn.commit()
        before = self._valuation()
        with self.assertRaises(ValueError) as ctx:
            service.revalue(self.conn, "H-2026-042", self.accountant)
        self.assertIn("原估值未改动", str(ctx.exception))
        self.assertEqual(self._valuation(), before)

    def test_wrong_date_is_rejected_before_revaluation(self):
        service.set_reporting_period(self.conn, {
            "periodStart": "2026-11-01", "periodEnd": "2026-11-30",
        }, ADMIN)
        before = self._valuation()
        with self.assertRaises(ValueError) as ctx:
            service.revalue(self.conn, "H-2026-042", self.accountant)
        self.assertIn("行情日期", str(ctx.exception))
        self.assertEqual(self._valuation(), before)

    def test_wrong_commodity_key_is_rejected_and_does_not_mutate(self):
        self.conn.execute("UPDATE market_data SET key = '错误-' || key WHERE kind = 'commodity'")
        self.conn.commit()
        before = self._valuation()
        with self.assertRaises(ValueError) as ctx:
            service.revalue(self.conn, "H-2026-042", self.accountant)
        self.assertIn("缺少与当前关系匹配的行情快照", str(ctx.exception))
        self.assertEqual(self._valuation(), before)

    def _snapshot_payload(self):
        payload = {"asOf": "2026-12-31", "source": "任务行情导入"}
        for kind in ("fx_spot", "fx_forward", "commodity", "rates"):
            payload[kind] = {r["key"]: float(r["value"]) for r in self.conn.execute(
                "SELECT key, value FROM market_data WHERE kind = ? ORDER BY key", (kind,)).fetchall()}
        return payload

    def test_snapshot_import_is_task_sourced_and_idempotent(self):
        payload = self._snapshot_payload()
        count = self.conn.execute("SELECT COUNT(*) FROM market_data").fetchone()[0]
        result = service.import_market_snapshot(self.conn, payload, self.accountant)
        self.assertEqual(result["count"], count)
        meta = service.market_meta(self.conn)
        self.assertEqual((meta["as_of"], meta["source"], meta["count"]), ("2026-12-31", "任务行情导入", count))
        service.import_market_snapshot(self.conn, payload, self.accountant)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM market_data").fetchone()[0], count)

    def test_snapshot_import_rejects_date_outside_period(self):
        payload = self._snapshot_payload()
        before = self.conn.execute("SELECT COUNT(*) FROM market_data").fetchone()[0]
        payload["asOf"] = "2027-01-15"
        with self.assertRaises(ValueError):
            service.import_market_snapshot(self.conn, payload, self.accountant)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM market_data").fetchone()[0], before)

    def test_matching_snapshot_can_revalue(self):
        before = self._valuation()
        service.revalue(self.conn, "H-2026-042", self.accountant)
        self.assertEqual(self._valuation()[0], before[0])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action = '按市场数据重估' AND object_id = 'H-2026-042'"
        ).fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
