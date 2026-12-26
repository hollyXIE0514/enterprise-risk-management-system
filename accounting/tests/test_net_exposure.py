"""净敞口归集与列报测试。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import build, measure  # noqa: E402
from engine.models import Case  # noqa: E402
from server import auth, db, service  # noqa: E402

CASES = ROOT / "cases"


class NetExposureTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_grouping(self):
        rows = service.net_exposures(self.conn)
        usd_jan = next(r for r in rows if r["currency"] == "USD" and r["bucket"] == "2027-01")
        eur_feb = next(r for r in rows if r["currency"] == "EUR" and r["bucket"] == "2027-02")
        self.assertEqual(usd_jan["net"], 1000000.0)
        self.assertEqual(eur_feb["net"], -800000.0)
        self.assertEqual(usd_jan["count"], 1)

    def test_direction_override(self):
        csv_text = (
            "主体,单据号,描述,类型,风险,币种,金额,单位,标的,到期日,是否极可能,方向\n"
            "华东制造有限公司,SO-NET-1,美元销售,极可能发生的预期交易,外汇风险,USD,500000,,USD/CNY,2027-01-31,是,付\n"
        )
        rows = service.parse_exposure_csv(csv_text)
        service.import_exposures(self.conn, rows, self.user)
        item = next(r for r in service.net_exposures(self.conn) if r["currency"] == "USD" and r["bucket"] == "2027-01")
        self.assertEqual(item["net"], 500000.0)

    def test_elimination_reduces_net_exposure(self):
        before = service.net_exposures(self.conn)
        usd = next(r for r in before if r["currency"] == "USD" and r["bucket"] == "2027-01")
        service.add_elimination(self.conn, {
            "fromEntityId": "E-001", "toEntityId": "E-002", "effect": "exposure",
            "amount": 1000000, "reference": "SO-8821",
        }, {"name": "陈可"})
        after = service.net_exposures(self.conn)
        usd_after = next(r for r in after if r["currency"] == "USD" and r["bucket"] == "2027-01")
        self.assertAlmostEqual(usd_after["net"], usd["net"] - 1000000, places=2)
        self.assertAlmostEqual(usd_after["eliminated"], 1000000, places=2)

    def test_consolidated_cny_exposure(self):
        report = service.consolidated_net_exposures(self.conn)
        self.assertEqual(report["groupCurrency"], "CNY")
        usd = next(r for r in report["rows"] if r["currency"] == "USD" and r["bucket"] == "2027-01")
        self.assertAlmostEqual(usd["net"], 7050000.0, places=2)
        self.assertAlmostEqual(report["summary"]["net"], 17520000.0, places=2)

    def test_consolidated_exposure_after_elimination(self):
        service.add_elimination(self.conn, {
            "fromEntityId": "E-001", "toEntityId": "E-002", "effect": "exposure",
            "amount": 1000000, "reference": "SO-8821",
        }, {"name": "陈可"})
        report = service.consolidated_net_exposures(self.conn)
        usd = next(r for r in report["rows"] if r["currency"] == "USD" and r["bucket"] == "2027-01")
        self.assertAlmostEqual(usd["net"], 0.0, places=2)
        self.assertAlmostEqual(usd["eliminated"], 7050000.0, places=2)

    def test_net_exposure_pnl_account(self):
        data = json.loads((CASES / "case_cf_export.json").read_text(encoding="utf-8"),
                          parse_float=Decimal, parse_int=Decimal)
        data["relation"]["net_exposure"] = True
        case = Case.from_dict(data)
        m = measure(case.relation, case.valuation)
        entries = build(case.relation, m, case.valuation.as_of)
        accounts = [line.account for line in entries[0].lines]
        self.assertIn("套期损益", accounts)
        self.assertNotIn("投资收益——套期无效部分", accounts)


if __name__ == "__main__":
    unittest.main()
