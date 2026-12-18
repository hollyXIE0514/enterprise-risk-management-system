"""曲线估值与重估测试。"""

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

from engine.models import Case, InstrumentKind  # noqa: E402
from engine.pricing import MarketData, revalue  # noqa: E402
from server import auth, db, service  # noqa: E402

CASES = ROOT / "cases"
SEED = json.loads((ROOT / "server" / "seed_meta.json").read_text(encoding="utf-8"))
MARKET = MarketData.from_dict(SEED["market"])


def load_case(name: str) -> Case:
    raw = json.loads((CASES / name).read_text(encoding="utf-8"), parse_float=Decimal, parse_int=Decimal)
    return Case.from_dict(raw)


class PricingTests(unittest.TestCase):
    def test_fx_export(self):
        case = load_case("case_cf_export.json")
        instrument, hedged = revalue(case.relation, MARKET)
        self.assertEqual(instrument, Decimal("31000.00"))
        self.assertEqual(hedged, Decimal("-30000.00"))

    def test_fx_purchase(self):
        case = load_case("case_ratio_drift.json")
        instrument, hedged = revalue(case.relation, MARKET)
        self.assertAlmostEqual(float(instrument), 158000.0, delta=1.0)
        self.assertEqual(hedged, Decimal("-210000.00"))

    def test_copper_futures(self):
        case = load_case("case_fv_copper.json")
        instrument, hedged = revalue(case.relation, MARKET)
        self.assertEqual(instrument, Decimal("1180000.00"))
        self.assertEqual(hedged, Decimal("-1250000.00"))

    def test_interest_rate_swap(self):
        case = load_case("case_ir_swap.json")
        instrument, hedged = revalue(case.relation, MARKET)
        self.assertEqual(instrument, Decimal("420000.00"))
        self.assertEqual(hedged, Decimal("-400000.00"))

    def test_unsupported_tool(self):
        case = load_case("case_cf_export.json")
        object.__setattr__(case.relation.instrument, "kind", InstrumentKind.OPTION)
        with self.assertRaises(ValueError):
            revalue(case.relation, MARKET)


class RevalueServiceTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_revalue_writes_valuation(self):
        before = len(service.audit_log(self.conn))
        updated = service.revalue(self.conn, "H-2026-031", self.user)
        self.assertEqual(updated["valuation"]["instrumentFV"], 31000.0)
        self.assertEqual(updated["valuation"]["hedgedPV"], -30000.0)
        self.assertEqual(updated["valuation"]["reserve"], 30000.0)
        self.assertEqual(len(service.audit_log(self.conn)), before + 1)

    def test_terminated_cannot_revalue(self):
        with self.assertRaises(ValueError):
            service.revalue(self.conn, "H-2025-096", self.user)

    def test_market_payload(self):
        mkt = service.market(self.conn)
        self.assertEqual(mkt.as_of.isoformat(), "2026-12-31")
        self.assertIn("USD/CNY", mkt.fx_forward)


if __name__ == "__main__":
    unittest.main()
