"""Finite-tree exercise decisions using observed path prefixes only."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_operational import ScenarioNode
from app.derivative.pricing_path_exercise import price_path_exercise_tree


class PathExerciseTests(unittest.TestCase):
    def test_early_exercise_can_exceed_european_on_same_tree(self):
        root = ScenarioNode(120, ((1, ScenarioNode(100)),))
        payoff = lambda prefix: max(prefix[-1] - 100, 0)
        european = price_path_exercise_tree(root, (1,), (1,), payoff)
        american = price_path_exercise_tree(root, (0, 1), (1,), payoff)
        self.assertEqual(european, 0)
        self.assertEqual(american, 20)

    def test_asian_exercise_uses_only_prefix_average(self):
        root = ScenarioNode(100, ((.5, ScenarioNode(120)),
                                  (.5, ScenarioNode(80))))
        seen = []

        def payoff(prefix):
            seen.append(prefix)
            return max(sum(prefix) / len(prefix) - 100, 0)

        value = price_path_exercise_tree(root, (0, 1), (1,), payoff)
        self.assertAlmostEqual(value, 5)
        self.assertIn((100,), seen)
        self.assertIn((100, 120), seen)
        self.assertIn((100, 80), seen)

    def test_terminal_exercise_date_and_finite_payoff_are_required(self):
        root = ScenarioNode(1, ((1, ScenarioNode(2)),))
        with self.assertRaises(ValueError):
            price_path_exercise_tree(root, (0,), (1,), lambda prefix: 1)
        with self.assertRaises(ValueError):
            price_path_exercise_tree(root, (1,), (1,),
                                     lambda prefix: float("nan"))

    def test_holder_can_let_negative_terminal_exercise_expire(self):
        self.assertEqual(price_path_exercise_tree(
            ScenarioNode(1), (0,), (), lambda prefix: prefix[-1] - 2), 0)
