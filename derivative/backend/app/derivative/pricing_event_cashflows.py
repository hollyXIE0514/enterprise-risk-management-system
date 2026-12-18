"""Discount code-owned path events at their actual observation dates.

The rule sees only an immutable observed prefix. The first-touch helper is
for discrete monitoring; continuous between-grid touch dates need a separate
validated method and are not inferred from this sampled grid.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .pricing_analytic import _number
from .pricing_path import PathPrice, _path, _summarize, _time_grid


@dataclass(frozen=True)
class FirstTouchRebate:
    direction: str
    barrier: float
    rebate: float
    inclusive: bool
    prior_hit: bool

    def __call__(self, prefix: Sequence[float]) -> float:
        levels = _path(prefix)
        barrier = _number("barrier", self.barrier)
        rebate = _number("rebate", self.rebate, nonnegative=True)
        if (self.direction not in ("UP", "DOWN") or
                type(self.inclusive) is not bool or
                type(self.prior_hit) is not bool):
            raise ValueError("touch direction and prior state must be explicit")
        if self.prior_hit:
            return 0.0

        def touched(level: float) -> bool:
            if self.direction == "UP":
                return level >= barrier if self.inclusive else level > barrier
            return level <= barrier if self.inclusive else level < barrier

        return (rebate if touched(levels[-1]) and
                not any(touched(level) for level in levels[:-1]) else 0.0)


def price_lognormal_event_cashflows(
        initial_level: float, drift_rate: float, volatility: float,
        time_grid: Sequence[float], discount_factors: Sequence[float],
        event_cashflow: Callable[[tuple[float, ...]], float], *,
        paths: int, seed: int) -> PathPrice:
    """Simulate lognormal paths and discount each prefix event separately."""
    initial = _number("initial level", initial_level, positive=True)
    drift = _number("drift rate", drift_rate)
    sigma = _number("volatility", volatility, nonnegative=True)
    grid = _time_grid(time_grid)
    if (not isinstance(discount_factors, (list, tuple)) or
            len(discount_factors) != len(grid)):
        raise ValueError("one discount factor per observation date required")
    discounts = tuple(_number("discount factor", value, positive=True)
                      for value in discount_factors)
    if (not callable(event_cashflow) or type(paths) is not int or paths < 2 or
            type(seed) is not int):
        raise ValueError("code-owned event, path count and seed required")
    rng = random.Random(seed)
    discounted = []
    for _ in range(paths):
        levels = [initial]
        cashflows = [_number("event cash flow", event_cashflow(tuple(levels))) *
                     discounts[0]]
        for i, (left, right) in enumerate(zip(grid, grid[1:]), start=1):
            dt = right - left
            shock = 0 if sigma == 0 else rng.gauss(0, 1)
            try:
                level = levels[-1] * math.exp(
                    (drift - .5 * sigma * sigma) * dt +
                    sigma * math.sqrt(dt) * shock)
            except OverflowError:
                raise ValueError("event path level exceeds finite range") from None
            if not math.isfinite(level) or level <= 0:
                raise ValueError("event path level outside positive domain")
            levels.append(level)
            cashflows.append(_number("event cash flow",
                                     event_cashflow(tuple(levels))) * discounts[i])
        total = math.fsum(cashflows)
        if not math.isfinite(total):
            raise ValueError("discounted event cash flow is not finite")
        discounted.append(total)
    return _summarize(discounted, paths, seed)
