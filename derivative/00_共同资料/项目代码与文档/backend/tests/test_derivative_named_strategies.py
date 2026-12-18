"""Dimensionless contracts for seven named option combinations."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_strategies import (
    StrategyLeg,
    price_named_strategy,
    strategy_payoff_at_expiry,
)


def leg(name, right, strike, side, quantity=1, unit_price=0.1):
    return StrategyLeg(name, right, strike, side, quantity, 1, unit_price,
                       "UNDERLYING", "EXPIRY", "SETTLEMENT", "CURRENCY")


class NamedStrategyTests(unittest.TestCase):
    def test_straddle_requires_equal_strikes_and_opposite_option_rights(self):
        legs = (leg("CALL", "CALL", 1, "LONG", unit_price=0.2),
                leg("PUT", "PUT", 1, "LONG", unit_price=0.3))
        result = price_named_strategy("STRADDLE", legs)
        self.assertEqual(result.present_value, 0.5)
        self.assertEqual(strategy_payoff_at_expiry("STRADDLE", legs, 1.5), 0.5)
        with self.assertRaises(ValueError):
            price_named_strategy("STRADDLE", (legs[0], leg("PUT", "PUT", 0.8, "LONG")))

    def test_strangle_requires_put_strike_below_call_strike(self):
        legs = (leg("PUT", "PUT", 0.8, "LONG"),
                leg("CALL", "CALL", 1.2, "LONG"))
        self.assertAlmostEqual(strategy_payoff_at_expiry("STRANGLE", legs, 1.5), 0.3)
        with self.assertRaises(ValueError):
            price_named_strategy("STRANGLE", (leg("PUT", "PUT", 1.3, "LONG"),
                                               legs[1]))

    def test_strip_and_strap_use_explicit_two_to_one_ratios(self):
        strip = (leg("PUT", "PUT", 1, "LONG", quantity=2),
                 leg("CALL", "CALL", 1, "LONG"))
        strap = (leg("PUT", "PUT", 1, "LONG"),
                 leg("CALL", "CALL", 1, "LONG", quantity=2))
        self.assertEqual(strategy_payoff_at_expiry("STRIP", strip, 0.5), 1)
        self.assertEqual(strategy_payoff_at_expiry("STRAP", strap, 1.5), 1)
        with self.assertRaises(ValueError):
            price_named_strategy("STRIP", (leg("PUT", "PUT", 1, "LONG"), strip[1]))

    def test_butterfly_uses_outer_one_center_two_one_structure(self):
        legs = (leg("LOW", "CALL", 1, "LONG"),
                leg("MID", "CALL", 2, "SHORT", quantity=2),
                leg("HIGH", "CALL", 3, "LONG"))
        self.assertEqual(strategy_payoff_at_expiry("BUTTERFLY_SPREAD", legs, 2), 1)
        self.assertEqual(strategy_payoff_at_expiry("BUTTERFLY_SPREAD", legs, 4), 0)
        with self.assertRaises(ValueError):
            price_named_strategy("BUTTERFLY_SPREAD", (legs[0],
                                 leg("MID", "CALL", 2, "SHORT"), legs[2]))

    def test_broken_wing_is_not_misclassified_as_standard_butterfly(self):
        legs = (leg("LOW", "CALL", 1, "LONG"),
                leg("MID", "CALL", 2, "SHORT", quantity=2),
                leg("HIGH", "CALL", 4, "LONG"))
        with self.assertRaises(ValueError):
            price_named_strategy("BUTTERFLY_SPREAD", legs)

    def test_bull_and_bear_spreads_have_opposite_slope(self):
        bull = (leg("LOW", "CALL", 1, "LONG"),
                leg("HIGH", "CALL", 2, "SHORT"))
        bear = (leg("LOW", "CALL", 1, "SHORT"),
                leg("HIGH", "CALL", 2, "LONG"))
        self.assertEqual(strategy_payoff_at_expiry("BULL_SPREAD", bull, 3), 1)
        self.assertEqual(strategy_payoff_at_expiry("BEAR_SPREAD", bear, 3), -1)
        with self.assertRaises(ValueError):
            price_named_strategy("BEAR_SPREAD", bull)

    def test_put_spread_variants_and_put_butterfly(self):
        bull_put = (leg("LOW", "PUT", 1, "LONG"),
                    leg("HIGH", "PUT", 2, "SHORT"))
        bear_put = (leg("LOW", "PUT", 1, "SHORT"),
                    leg("HIGH", "PUT", 2, "LONG"))
        butterfly = (leg("LOW", "PUT", 1, "LONG"),
                     leg("MID", "PUT", 2, "SHORT", quantity=2),
                     leg("HIGH", "PUT", 3, "LONG"))
        self.assertEqual(strategy_payoff_at_expiry("BULL_SPREAD", bull_put, 0), -1)
        self.assertEqual(strategy_payoff_at_expiry("BEAR_SPREAD", bear_put, 0), 1)
        self.assertEqual(strategy_payoff_at_expiry("BUTTERFLY_SPREAD", butterfly, 2), 1)

    def test_mismatched_underlying_or_settlement_is_rejected(self):
        call = leg("CALL", "CALL", 1, "LONG")
        put = StrategyLeg("PUT", "PUT", 1, "LONG", 1, 1, 0.1,
                          "ANOTHER", "EXPIRY", "SETTLEMENT", "CURRENCY")
        with self.assertRaises(ValueError):
            price_named_strategy("STRADDLE", (call, put))


if __name__ == "__main__":
    unittest.main()
