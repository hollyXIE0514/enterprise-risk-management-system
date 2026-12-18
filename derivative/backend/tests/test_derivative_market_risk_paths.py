from datetime import date
import math
import unittest

from backend.app.derivative.market_risk_paths import GarchState, sample_aligned_shocks, simulate_garch


class MarketRiskPathTests(unittest.TestCase):
    def test_garch_step_and_price(self):
        prices = simulate_garch(100, GarchState(.0001, .1, .8, .0004), (1.0, 1.0))
        self.assertEqual(prices[0], 100)
        self.assertAlmostEqual(math.log(prices[1] / prices[0]), .02)
        self.assertAlmostEqual(math.log(prices[2] / prices[1]), math.sqrt(.00046))

    def test_paired_shocks_keep_same_day_relation_and_seed(self):
        first, second = date(2030, 1, 1), date(2030, 1, 2)
        spot = {second: 1.0, first: -1.0}
        future = {first: 1.0, second: -1.0}
        paths = sample_aligned_shocks(spot, future, path_count=4, step_count=3, seed=13)
        again = sample_aligned_shocks(dict(reversed(spot.items())), future,
                                      path_count=4, step_count=3, seed=13)
        self.assertEqual(paths, again)
        self.assertEqual(tuple(map(len, paths)), (3, 3, 3, 3))
        self.assertEqual({pair for path in paths for pair in path}, {(-1, 1), (1, -1)})

    def test_rejects_unaligned_residuals(self):
        first, second, third = (date(2030, 1, i) for i in (1, 2, 3))
        for future in ({first: 1, third: -1}, {first: 1}, {first: 1, second: math.nan}):
            with self.subTest(future=future), self.assertRaises(ValueError):
                sample_aligned_shocks({first: -1, second: 1}, future,
                                      path_count=1, step_count=1, seed=1)
        with self.assertRaises(ValueError):
            sample_aligned_shocks({first: 1}, {first: 1}, path_count=1, step_count=1, seed=1)

    def test_rejects_invalid_variance_and_unrepresentable_prices(self):
        for state in (GarchState(.0001, .1, .9, .0004), GarchState(.0001, .1, .8, 0),
                      GarchState(math.nan, .1, .8, .0004)):
            with self.subTest(state=state), self.assertRaises(ValueError):
                simulate_garch(100, state, (1.0,))
        for shock in (math.inf, 100000, -100000):
            with self.subTest(shock=shock), self.assertRaises(ValueError):
                simulate_garch(100, GarchState(.0001, .1, .8, .0004), (shock,))
