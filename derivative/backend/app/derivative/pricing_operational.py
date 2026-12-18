"""Finite-tree backward induction for unit swing and storage optionality.

The caller supplies a calibrated risk-neutral tree and per-step discount
factors. This module neither creates market scenarios nor optimizes with
knowledge of later prices. Quantities are integer units by design.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .pricing_analytic import _number


@dataclass(frozen=True)
class ScenarioNode:
    price: float
    branches: tuple[tuple[float, ScenarioNode], ...] = ()


def _validated_tree(root: ScenarioNode,
                    discount_factors: Sequence[float]) -> tuple[float, ...]:
    if not isinstance(root, ScenarioNode):
        raise ValueError("scenario root must be a node")

    def depth(node: ScenarioNode, ancestors: frozenset[int]) -> int:
        if not isinstance(node, ScenarioNode) or id(node) in ancestors:
            raise ValueError("scenario tree has an invalid node or cycle")
        _number("scenario price", node.price)
        if not isinstance(node.branches, (list, tuple)):
            raise ValueError("scenario branches must be a sequence")
        if not node.branches:
            return 1
        probabilities = []
        depths = []
        for branch in node.branches:
            if not isinstance(branch, (list, tuple)) or len(branch) != 2:
                raise ValueError("branch needs probability and child")
            probability = _number("branch probability", branch[0],
                                  nonnegative=True)
            probabilities.append(probability)
            depths.append(depth(branch[1], ancestors | {id(node)}))
        if abs(math.fsum(probabilities) - 1) > 1e-12 or len(set(depths)) != 1:
            raise ValueError("branch probabilities or terminal dates disagree")
        return 1 + depths[0]

    layers = depth(root, frozenset())
    if (not isinstance(discount_factors, (list, tuple)) or
            len(discount_factors) != layers - 1):
        raise ValueError("one discount factor per tree transition is required")
    return tuple(_number("step discount", value, positive=True)
                 for value in discount_factors)


def _count(name: str, value: int) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def price_swing_tree(root: ScenarioNode, strike: float,
                     minimum_exercises: int, maximum_exercises: int,
                     discount_factors: Sequence[float]) -> float:
    """Optimize zero or one unit exercise at each node subject to totals."""
    discounts = _validated_tree(root, discount_factors)
    strike = _number("swing strike", strike)
    minimum = _count("minimum exercises", minimum_exercises)
    maximum = _count("maximum exercises", maximum_exercises)
    if minimum > maximum or minimum > len(discounts) + 1:
        raise ValueError("swing exercise limits are infeasible")
    memo: dict[tuple[int, int, int], float] = {}

    def value(node: ScenarioNode, date: int, used: int) -> float:
        key = id(node), date, used
        if key in memo:
            return memo[key]
        candidates = []
        for action in (0, 1):
            new_used = used + action
            if new_used > maximum:
                continue
            immediate = action * (node.price - strike)
            if not node.branches:
                if new_used >= minimum:
                    candidates.append(immediate)
                continue
            future = [value(child, date + 1, new_used)
                      for probability, child in node.branches if probability > 0]
            if any(next_value == -math.inf for next_value in future):
                continue
            expected = math.fsum(probability * value(child, date + 1, new_used)
                                 for probability, child in node.branches
                                 if probability > 0)
            candidates.append(immediate + discounts[date] * expected)
        result = max(candidates, default=-math.inf)
        memo[key] = result
        return result

    result = value(root, 0, 0)
    if not math.isfinite(result):
        raise ValueError("no feasible swing exercise policy")
    return result


def price_storage_tree(root: ScenarioNode, initial_inventory: int,
                       terminal_inventory: int, capacity: int,
                       inject_limit: int, withdraw_limit: int,
                       discount_factors: Sequence[float],
                       fee_per_unit: float = 0) -> float:
    """Optimize integer-unit injection/withdrawal with terminal inventory."""
    discounts = _validated_tree(root, discount_factors)
    initial = _count("initial inventory", initial_inventory)
    terminal = _count("terminal inventory", terminal_inventory)
    capacity = _count("capacity", capacity)
    inject = _count("injection limit", inject_limit)
    withdraw = _count("withdrawal limit", withdraw_limit)
    fee = _number("fee per unit", fee_per_unit, nonnegative=True)
    if initial > capacity or terminal > capacity:
        raise ValueError("inventory exceeds storage capacity")
    memo: dict[tuple[int, int, int], float] = {}

    def value(node: ScenarioNode, date: int, inventory: int) -> float:
        key = id(node), date, inventory
        if key in memo:
            return memo[key]
        candidates = []
        for action in range(-min(withdraw, inventory),
                            min(inject, capacity - inventory) + 1):
            next_inventory = inventory + action
            immediate = -action * node.price - abs(action) * fee
            if not node.branches:
                if next_inventory == terminal:
                    candidates.append(immediate)
                continue
            future = [value(child, date + 1, next_inventory)
                      for probability, child in node.branches if probability > 0]
            if any(next_value == -math.inf for next_value in future):
                continue
            expected = math.fsum(probability * value(child, date + 1, next_inventory)
                                 for probability, child in node.branches
                                 if probability > 0)
            candidates.append(immediate + discounts[date] * expected)
        result = max(candidates, default=-math.inf)
        memo[key] = result
        return result

    result = value(root, 0, initial)
    if not math.isfinite(result):
        raise ValueError("no feasible storage schedule")
    return result
