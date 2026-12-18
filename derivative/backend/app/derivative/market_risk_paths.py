"""Generate price paths from supplied GARCH states and filtered shocks."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
import math
import random


def _finite(value: float) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


@dataclass(frozen=True)
class GarchState:
    omega: float
    alpha: float
    beta: float
    next_variance: float


def simulate_garch(start_price: float, state: GarchState, shocks: Sequence[float]) -> tuple[float, ...]:
    """Use zero conditional mean. The first shock uses next_variance."""
    omega, alpha, beta, variance = state.omega, state.alpha, state.beta, state.next_variance
    if (not all(_finite(x) for x in (start_price, omega, alpha, beta, variance))
            or start_price <= 0 or omega <= 0 or variance <= 0
            or alpha < 0 or beta < 0 or alpha + beta >= 1):
        raise ValueError('invalid GARCH price, parameters or initial variance')

    price = float(start_price)
    prices = [price]
    for shock in shocks:
        if not _finite(shock):
            raise ValueError('GARCH shock must be finite')
        change = math.sqrt(variance) * shock
        try:
            price *= math.exp(change)
        except OverflowError as error:
            raise ValueError('GARCH produced an unrepresentable price') from error
        variance = omega + alpha * (change * change) + beta * variance
        if price <= 0 or not math.isfinite(price) or not math.isfinite(variance):
            raise ValueError('GARCH produced an unrepresentable price or variance')
        prices.append(price)
    return tuple(prices)


def sample_aligned_shocks(spot: Mapping[date, float], future: Mapping[date, float], *,
                          path_count: int, step_count: int, seed: int
                          ) -> tuple[tuple[tuple[float, float], ...], ...]:
    """Resample synchronous standardized residual pairs with replacement."""
    if (len(spot) < 2 or set(spot) != set(future) or any(type(day) is not date for day in spot)):
        raise ValueError('at least two aligned dates of residual pairs are required')
    if (type(path_count) is not int or path_count < 1 or type(step_count) is not int
            or step_count < 1 or type(seed) is not int):
        raise ValueError('positive path and step counts and an integer seed are required')
    pairs = tuple((spot[day], future[day]) for day in sorted(spot))
    if any(not _finite(spot_shock) or not _finite(future_shock) for spot_shock, future_shock in pairs):
        raise ValueError('residual pairs must be finite')
    generator = random.Random(seed)
    return tuple(tuple(generator.choice(pairs) for _ in range(step_count)) for _ in range(path_count))
