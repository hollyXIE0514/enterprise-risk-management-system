"""Finite-tree single-exercise valuation using observed path state only.

The supplied probability tree and payoff rule must be independently checked
against the contract. This tool does not generate or calibrate market paths,
model interim coupons, or execute source-text formulas.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from .pricing_analytic import _number
from .pricing_operational import ScenarioNode, _validated_tree


def price_path_exercise_tree(
        root: ScenarioNode, exercise_indices: Sequence[int],
        discount_factors: Sequence[float],
        exercise_value: Callable[[tuple[float, ...]], float]) -> float:
    """Choose max(current exercise, discounted continuation) at each node."""
    discounts = _validated_tree(root, discount_factors)
    expiry_index = len(discounts)
    if (not isinstance(exercise_indices, (list, tuple)) or
            not exercise_indices or
            any(type(i) is not int or i < 0 or i > expiry_index
                for i in exercise_indices) or
            tuple(exercise_indices) != tuple(sorted(set(exercise_indices))) or
            exercise_indices[-1] != expiry_index or
            not callable(exercise_value)):
        raise ValueError("ordered exercise dates including expiry and rule required")
    dates = set(exercise_indices)

    def value(node: ScenarioNode, prefix: tuple[float, ...]) -> float:
        date = len(prefix) - 1
        if node.branches:
            continuation = discounts[date] * math.fsum(
                probability * value(child, prefix + (child.price,))
                for probability, child in node.branches if probability > 0)
        else:
            continuation = 0.0
        if date in dates:
            exercise = _number("exercise payoff", exercise_value(prefix))
            result = max(exercise, continuation)
        else:
            result = continuation
        if not math.isfinite(result):
            raise ValueError("tree exercise value is not finite")
        return result

    return value(root, (root.price,))
