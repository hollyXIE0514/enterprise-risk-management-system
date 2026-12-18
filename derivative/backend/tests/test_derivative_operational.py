"""Small risk-neutral decision trees with hand-derived option values."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_operational import (
    ScenarioNode, price_storage_tree, price_swing_tree,
)


class OperationalOptionTests(unittest.TestCase):
    def test_swing_uses_expected_future_value_not_future_peek(self):
        root = ScenarioNode(1, ((.5, ScenarioNode(2)),
                                (.5, ScenarioNode(0))))
        self.assertAlmostEqual(price_swing_tree(root, 1, 0, 1, (1,)), .5)

    def test_swing_minimum_exercise_can_force_a_loss(self):
        root = ScenarioNode(1, ((1, ScenarioNode(0)),))
        self.assertAlmostEqual(price_swing_tree(root, 2, 1, 1, (1,)), -1)

    def test_storage_decision_uses_node_information_only(self):
        root = ScenarioNode(1, ((.5, ScenarioNode(3)),
                                (.5, ScenarioNode(0))))
        result = price_storage_tree(root, initial_inventory=0,
                                    terminal_inventory=0, capacity=1,
                                    inject_limit=1, withdraw_limit=1,
                                    discount_factors=(1,))
        self.assertAlmostEqual(result, .5)

    def test_infeasible_inventory_and_invalid_probabilities_are_rejected(self):
        root = ScenarioNode(1, ((.8, ScenarioNode(2)),))
        with self.assertRaises(ValueError):
            price_swing_tree(root, 1, 0, 1, (1,))
        valid = ScenarioNode(1, ((1, ScenarioNode(2)),))
        with self.assertRaises(ValueError):
            price_storage_tree(valid, 0, 2, 1, 1, 1, (1,))
