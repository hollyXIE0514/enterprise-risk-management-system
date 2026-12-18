"""Data-only state and payoff rules for term-defined commodity option forms.

This interpreter accepts threshold transitions and terminal piecewise-linear
cash payoffs. It cannot execute source text or infer rules from product names.
Payments at trigger dates, unsupported state changes and non-linear payoff
segments require additional verified rule types rather than approximation.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .pricing_analytic import _number
from .pricing_path import _path


@dataclass(frozen=True)
class PayoffCurve:
    points: tuple[tuple[float, float], ...]
    left_extrapolation: str
    right_extrapolation: str

    def validate(self) -> tuple[tuple[float, float], ...]:
        """Validate the entire curve, including states a path may never reach."""
        if (not isinstance(self.points, (list, tuple)) or not self.points or
                self.left_extrapolation not in ("FLAT", "LINEAR", "REJECT") or
                self.right_extrapolation not in ("FLAT", "LINEAR", "REJECT")):
            raise ValueError("piecewise payoff curve is incomplete")
        points = []
        for point in self.points:
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                raise ValueError("curve points must be level-payoff pairs")
            x = _number("curve level", point[0])
            y = _number("curve payoff", point[1])
            if points and x <= points[-1][0]:
                raise ValueError("curve levels must be strictly ordered")
            points.append((x, y))
        if len(points) < 2 and (self.left_extrapolation == "LINEAR" or
                                self.right_extrapolation == "LINEAR"):
            raise ValueError("linear extrapolation needs two curve points")
        return tuple(points)

    def __call__(self, terminal_level: float) -> float:
        level = _number("terminal level", terminal_level)
        points = self.validate()

        def segment(a: tuple[float, float], b: tuple[float, float]) -> float:
            value = a[1] + (level - a[0]) * ((b[1] - a[1]) / (b[0] - a[0]))
            if not math.isfinite(value):
                raise ValueError("curve interpolation is not finite")
            return value

        if level < points[0][0]:
            if self.left_extrapolation == "REJECT":
                raise ValueError("left payoff extrapolation was not authorized")
            if self.left_extrapolation == "FLAT":
                return points[0][1]
            if len(points) < 2:
                raise ValueError("linear extrapolation needs two curve points")
            return segment(points[0], points[1])
        if level > points[-1][0]:
            if self.right_extrapolation == "REJECT":
                raise ValueError("right payoff extrapolation was not authorized")
            if self.right_extrapolation == "FLAT":
                return points[-1][1]
            if len(points) < 2:
                raise ValueError("linear extrapolation needs two curve points")
            return segment(points[-2], points[-1])
        if level == points[-1][0]:
            return points[-1][1]
        for left, right in zip(points, points[1:]):
            if left[0] <= level <= right[0]:
                return segment(left, right)
        raise ValueError("terminal level could not be placed on curve")


@dataclass(frozen=True)
class ThresholdTransition:
    sequence: int
    observation_index: int
    from_state: str
    comparator: str
    threshold: float
    to_state: str


@dataclass(frozen=True)
class TermDefinedPathPayoff:
    product_code: str
    initial_state: str
    state_curves: tuple[tuple[str, PayoffCurve], ...]
    transitions: tuple[ThresholdTransition, ...]

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        if self.product_code not in ("LADDER_OPTION", "SHARK_FIN_OPTION"):
            raise ValueError("term-defined product code is not supported")
        if not isinstance(self.state_curves, (list, tuple)) or not self.state_curves:
            raise ValueError("each term-defined state needs a payoff curve")
        curves = {}
        for record in self.state_curves:
            if (not isinstance(record, (list, tuple)) or len(record) != 2 or
                    not isinstance(record[0], str) or not record[0] or
                    record[0] in curves or not isinstance(record[1], PayoffCurve)):
                raise ValueError("state payoff curves must have unique IDs")
            record[1].validate()
            curves[record[0]] = record[1]
        if self.initial_state not in curves:
            raise ValueError("initial state needs a payoff curve")
        if not isinstance(self.transitions, (list, tuple)):
            raise ValueError("state transitions must be an ordered sequence")
        previous_observation = -1
        for index, rule in enumerate(self.transitions):
            if (not isinstance(rule, ThresholdTransition) or
                    type(rule.sequence) is not int or rule.sequence != index + 1 or
                    type(rule.observation_index) is not int or
                    not 0 <= rule.observation_index < len(levels) or
                    rule.observation_index < previous_observation or
                    rule.from_state not in curves or rule.to_state not in curves or
                    rule.comparator not in ("GE", "GT", "LE", "LT")):
                raise ValueError("transition order or state reference is invalid")
            _number("transition threshold", rule.threshold)
            previous_observation = rule.observation_index
        state = self.initial_state
        for rule in self.transitions:
            if rule.from_state != state:
                continue
            observed = levels[rule.observation_index]
            crossed = {"GE": observed >= rule.threshold,
                       "GT": observed > rule.threshold,
                       "LE": observed <= rule.threshold,
                       "LT": observed < rule.threshold}[rule.comparator]
            if crossed:
                state = rule.to_state
        return curves[state](levels[-1])
