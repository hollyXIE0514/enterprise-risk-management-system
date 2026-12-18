"""Mathematical event programs for term-defined ladder and shark-fin payoffs."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_term_defined import (
    PayoffCurve,
    TermDefinedPathPayoff,
    ThresholdTransition,
)
from app.derivative.pricing_path import price_lognormal_paths


def flat(value):
    return PayoffCurve(((1, value),), "FLAT", "FLAT")


class TermDefinedPayoffTests(unittest.TestCase):
    def test_ladder_uses_declared_threshold_order_and_locked_state(self):
        payoff = TermDefinedPathPayoff(
            "LADDER_OPTION", "BASE",
            (("BASE", flat(0)), ("STEP1", flat(1)), ("STEP2", flat(2))),
            (ThresholdTransition(1, 1, "BASE", "GE", 1.5, "STEP1"),
             ThresholdTransition(2, 2, "STEP1", "GE", 2.5, "STEP2")),
        )
        self.assertEqual(payoff((1, 2, 3)), 2)
        self.assertEqual(payoff((1, 2, 1)), 1)

    def test_shark_fin_trigger_uses_distinct_post_trigger_curve(self):
        normal = PayoffCurve(((0, 0), (1, 0), (2, 1), (3, 1)),
                             "FLAT", "FLAT")
        payoff = TermDefinedPathPayoff(
            "SHARK_FIN_OPTION", "LIVE",
            (("LIVE", normal), ("TRIGGERED", flat(0.1))),
            (ThresholdTransition(1, 1, "LIVE", "GE", 2.5, "TRIGGERED"),),
        )
        self.assertEqual(payoff((1, 3, 2)), 0.1)
        self.assertEqual(payoff((1, 2, 2)), 1)

    def test_term_defined_payoff_can_be_valued_by_path_engine(self):
        payoff = TermDefinedPathPayoff(
            "SHARK_FIN_OPTION", "LIVE", (("LIVE", flat(1)),), (),
        )
        result = price_lognormal_paths(1, 0, 0, (0, 1), 0.9,
                                       payoff, paths=8, seed=3)
        self.assertEqual(result.value, 0.9)

    def test_same_date_transitions_follow_explicit_sequence(self):
        payoff = TermDefinedPathPayoff(
            "LADDER_OPTION", "BASE",
            (("BASE", flat(0)), ("STEP1", flat(1)), ("STEP2", flat(2))),
            (ThresholdTransition(1, 1, "BASE", "GE", 1.5, "STEP1"),
             ThresholdTransition(2, 1, "STEP1", "GE", 1.5, "STEP2")),
        )
        self.assertEqual(payoff((1, 2, 1)), 2)

    def test_missing_state_or_noncontiguous_event_order_is_rejected(self):
        missing = TermDefinedPathPayoff(
            "LADDER_OPTION", "BASE", (("BASE", flat(0)),),
            (ThresholdTransition(1, 1, "BASE", "GE", 1.5, "ABSENT"),),
        )
        with self.assertRaises(ValueError):
            missing((1, 2))
        wrong_order = TermDefinedPathPayoff(
            "LADDER_OPTION", "BASE", (("BASE", flat(0)),),
            (ThresholdTransition(2, 1, "BASE", "GE", 1.5, "BASE"),),
        )
        with self.assertRaises(ValueError):
            wrong_order((1, 2))

    def test_unreached_state_with_invalid_curve_blocks_valuation(self):
        payoff = TermDefinedPathPayoff(
            "SHARK_FIN_OPTION", "LIVE",
            (("LIVE", flat(1)),
             ("TRIGGERED", PayoffCurve((), "FLAT", "FLAT"))),
            (ThresholdTransition(1, 1, "LIVE", "GE", 1000, "TRIGGERED"),),
        )
        with self.assertRaises(ValueError):
            payoff((1, 1))

    def test_curve_does_not_extrapolate_without_explicit_policy(self):
        curve = PayoffCurve(((1, 0), (2, 1)), "REJECT", "REJECT")
        with self.assertRaises(ValueError):
            curve(3)


if __name__ == "__main__":
    unittest.main()
