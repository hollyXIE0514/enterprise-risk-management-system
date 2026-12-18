"""Contract-explicit path payoff boundaries, without case or market inputs."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_priority_path import (
    DoubleBarrierPayoff,
    FixedAfterStartPayoff,
    SeasonedLookbackPayoff,
    WeightedAsianPayoff,
)
from app.derivative.pricing_path import FixedAsianPayoff


class PriorityPathToolsTests(unittest.TestCase):
    def test_weighted_asian_includes_prior_fixings_and_explicit_weights(self):
        payoff = WeightedAsianPayoff("CALL", "FIXED", 2, (1, 2), (1, 3),
                                    prior_weighted_sum=1, prior_weight=1)
        self.assertAlmostEqual(payoff((1, 2, 3)), 0.4)

    def test_weighted_floating_asian_uses_final_price_as_strike_reference(self):
        payoff = WeightedAsianPayoff("CALL", "FLOATING", None, (0, 1), (1, 1),
                                    prior_weighted_sum=0, prior_weight=0)
        self.assertEqual(payoff((1, 2, 3)), 1.5)

    def test_equal_weights_reduce_to_unweighted_asian(self):
        path = (1, 2, 3)
        weighted = WeightedAsianPayoff("CALL", "FIXED", 1, (0, 1),
                                      (1, 1), 0, 0)
        self.assertEqual(weighted(path), FixedAsianPayoff("CALL", 1, (0, 1))(path))

    def test_weighted_asian_rejects_missing_weight(self):
        payoff = WeightedAsianPayoff("CALL", "FIXED", 2, (1, 2), (1,), 0, 0)
        with self.assertRaises(ValueError):
            payoff((1, 2, 3))

    def test_fully_fixed_asian_uses_prior_observations_without_future_fixing(self):
        payoff = WeightedAsianPayoff("CALL", "FIXED", 1, (), (),
                                    prior_weighted_sum=2, prior_weight=1)
        self.assertEqual(payoff((3,)), 1)

    def test_double_barrier_checks_both_boundaries_and_prior_hit(self):
        no_prior = DoubleBarrierPayoff("CALL", 1, "OUT", 0.5, 2,
                                       (0, 1, 2), True, True, 0.1, False)
        prior_hit = DoubleBarrierPayoff("CALL", 1, "OUT", 0.5, 2,
                                       (0, 1, 2), True, True, 0.1, True)
        self.assertEqual(no_prior((1, 1.5, 1.5)), 0.5)
        self.assertEqual(no_prior((1, 2, 1.5)), 0.1)
        self.assertEqual(prior_hit((1, 1.5, 1.5)), 0.1)

    def test_double_barrier_rejects_crossed_levels(self):
        payoff = DoubleBarrierPayoff("CALL", 1, "OUT", 2, 0.5,
                                     (0, 1), True, True, 0, False)
        with self.assertRaises(ValueError):
            payoff((1, 1))

    def test_expired_barrier_monitoring_keeps_prior_hit_state(self):
        payoff = DoubleBarrierPayoff("CALL", 1, "OUT", 0.5, 2,
                                     (), True, True, 0.1, True)
        self.assertEqual(payoff((1.5,)), 0.1)

    def test_seasoned_lookback_preserves_previously_seen_extremum(self):
        payoff = SeasonedLookbackPayoff("CALL", "FIXED", 1, (0, 1, 2),
                                       prior_extremum=4)
        self.assertEqual(payoff((1, 2, 1.5)), 3)

    def test_fully_observed_lookback_uses_locked_extremum(self):
        payoff = SeasonedLookbackPayoff("CALL", "FIXED", 1, (),
                                       prior_extremum=4)
        self.assertEqual(payoff((1.5,)), 3)

    def test_forward_start_after_strike_fixing_uses_locked_strike(self):
        payoff = FixedAfterStartPayoff("CALL", fixed_strike=1.2)
        self.assertAlmostEqual(payoff((1.1, 1.5)), 0.3)


if __name__ == "__main__":
    unittest.main()
