"""欧式期权估值与 Greeks 测试。"""

from __future__ import annotations

import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.models import Case, InstrumentKind  # noqa: E402
from engine.options import price_option  # noqa: E402
from engine.pricing import MarketData, revalue  # noqa: E402
from server import tools  # noqa: E402


class OptionTests(unittest.TestCase):
    def test_black_scholes_known_values(self):
        call = price_option("call", 100, 100, 1, 0.05, 0.2)
        put = price_option("put", 100, 100, 1, 0.05, 0.2)
        self.assertAlmostEqual(call["price"], 10.4506, places=3)
        self.assertAlmostEqual(put["price"], 5.5735, places=3)
        self.assertAlmostEqual(call["delta"], 0.6368, places=3)
        self.assertAlmostEqual(call["gamma"], 0.01876, places=4)
        self.assertAlmostEqual(call["vega"], 37.524, places=2)

    def test_short_position_flips_signs(self):
        long = price_option("call", 100, 100, 1, 0.05, 0.2, "long")
        short = price_option("call", 100, 100, 1, 0.05, 0.2, "short")
        self.assertAlmostEqual(short["price"], -long["price"])
        self.assertAlmostEqual(short["delta"], -long["delta"])

    def test_tool_returns_option_result(self):
        result = tools.execute(None, "price_option", {
            "option_type": "put", "spot": 100, "strike": 100, "years": 1,
            "rate": 0.05, "volatility": 0.2,
        }, {"role": "auditor"})
        self.assertAlmostEqual(result["result"]["price"], 5.5735, places=3)

    def test_option_relation_revalue(self):
        raw = json.loads((ROOT / "cases" / "case_cf_export.json").read_text(encoding="utf-8"),
                         parse_float=Decimal, parse_int=Decimal)
        case = Case.from_dict(raw)
        object.__setattr__(case.relation.instrument, "kind", InstrumentKind.OPTION)
        case.relation.instrument.terms.update({
            "option_type": "call", "strike": "7.20", "volatility": "0.08",
            "risk_free_rate": "0.02", "inception_spot": "7.15",
            "initial_option_price": "0.05", "position": "long",
        })
        seed = json.loads((ROOT / "server" / "seed_meta.json").read_text(encoding="utf-8"))
        market = MarketData.from_dict(seed["market"])
        instrument, hedged = revalue(case.relation, market)
        self.assertIsInstance(instrument, Decimal)
        self.assertIsInstance(hedged, Decimal)


if __name__ == "__main__":
    unittest.main()
