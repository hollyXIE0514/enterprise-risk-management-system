"""Dimensionless tree properties, independent of enterprise inputs."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_analytic import price_black76
from app.derivative.pricing_tree import price_binomial_option


class BinomialOptionPricingTests(unittest.TestCase):
    def test_one_step_risk_neutral_put_has_hand_derived_value(self):
        # u=2, d=1/2, p=1/3, down put payoff=1/2.
        value = price_binomial_option(1, 1, 0, 0, math.log(2), 1,
                                      "PUT", "EUROPEAN", steps=1)
        self.assertAlmostEqual(value, 1 / 3, places=14)

    def test_american_can_exercise_earlier_than_european(self):
        args = (1, 2, 0.1, 0, 0, 1, "PUT")
        european = price_binomial_option(*args, "EUROPEAN", steps=4)
        american = price_binomial_option(*args, "AMERICAN", steps=4)
        bermudan = price_binomial_option(*args, "BERMUDAN", steps=4,
                                         exercise_steps=(2, 4))
        self.assertAlmostEqual(european, math.exp(-0.1), places=14)
        self.assertEqual(american, 1)
        self.assertGreater(bermudan, european)
        self.assertLessEqual(bermudan, american)

    def test_european_future_tree_converges_to_black76(self):
        tree = price_binomial_option(1, 1, 0.05, 0, 0.2, 1,
                                     "CALL", "EUROPEAN", steps=400)
        analytic = price_black76(1, 1, 0.2, 1, math.exp(-0.05), "CALL")
        self.assertAlmostEqual(tree, analytic, delta=0.0002)

    def test_invalid_bermudan_grid_or_arbitrage_probability_is_rejected(self):
        with self.assertRaises(ValueError):
            price_binomial_option(1, 1, 0, 0, 0.2, 1, "PUT", "BERMUDAN",
                                  steps=4, exercise_steps=(3, 2))
        with self.assertRaises(ValueError):
            price_binomial_option(1, 1, 0, 2, 0.01, 1, "CALL", "EUROPEAN",
                                  steps=1)


if __name__ == "__main__":
    unittest.main()
