"""Local repricing sensitivities for explicit, code-owned price functions.

Factor units and bump conventions belong to the caller. Fixed random seeds
must be captured by stochastic repricers; a Greek is not a stress result.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from .pricing_analytic import _number


@dataclass(frozen=True)
class Sensitivity:
    factor: str
    base_value: float
    first: float
    second: float | None
    bump: float
    scheme: str
    refinement_error: float
    second_refinement_error: float | None


@dataclass(frozen=True)
class LegSensitivity:
    leg_id: str
    factor: str
    position_side: str
    quantity: float
    multiplier: float
    first: float
    second: float | None


@dataclass(frozen=True)
class AggregateSensitivity:
    first: float
    second: float | None


def finite_difference(
    pricer: Callable[[Mapping[str, float]], float],
    factors: Mapping[str, float], factor: str, bump: float, *,
    scheme: str = "CENTRAL",
) -> Sensitivity:
    """Reprice at stated absolute bumps; reject invalid model domains.

    CENTRAL returns first and second derivatives. FORWARD and BACKWARD
    return only the first derivative. Refinement error is the absolute
    difference between first derivatives at full and half bumps.
    """
    if not callable(pricer) or not isinstance(factors, Mapping) or not factors:
        raise ValueError("a code-owned pricer and explicit factors are required")
    if not isinstance(factor, str) or not factor or factor not in factors:
        raise ValueError("factor must name an existing scalar factor")
    if scheme not in ("CENTRAL", "FORWARD", "BACKWARD"):
        raise ValueError("unknown difference scheme")
    step = _number("bump", bump, positive=True)
    base_factors = {}
    for key, value in factors.items():
        if not isinstance(key, str) or not key:
            raise ValueError("factor names must be nonempty strings")
        base_factors[key] = _number(key, value)
    if base_factors[factor] + step == base_factors[factor] or step / 2 == 0:
        raise ValueError("bump is below floating point resolution")

    def value(offset: float) -> float:
        changed = dict(base_factors)
        changed[factor] += offset
        if not math.isfinite(changed[factor]):
            raise ValueError("bumped factor is not finite")
        try:
            return _number("repriced value", pricer(MappingProxyType(changed)))
        except (ArithmeticError, OverflowError) as exc:
            raise ValueError("repricer rejected the bumped factor domain") from exc

    base = value(0.0)

    def derivatives(h: float) -> tuple[float, float | None]:
        if scheme == "CENTRAL":
            plus, minus = value(h), value(-h)
            return ((plus - minus) / (2 * h),
                    (plus - 2 * base + minus) / (h * h))
        if scheme == "FORWARD":
            return (value(h) - base) / h, None
        return (base - value(-h)) / h, None

    first, second = derivatives(step)
    refined_first, refined_second = derivatives(step / 2)
    first = _number("first sensitivity", first)
    if second is not None:
        second = _number("second sensitivity", second)
    error = _number("refinement error", abs(refined_first - first),
                    nonnegative=True)
    second_error = (None if second is None else
                    _number("second refinement error",
                            abs(refined_second - second), nonnegative=True))
    return Sensitivity(factor, base, first, second, step, scheme, error,
                       second_error)


def aggregate_sensitivities(
    legs: Sequence[LegSensitivity],
) -> dict[str, AggregateSensitivity]:
    """Sum signed, scaled leg Greeks after external unit/currency checks."""
    if not isinstance(legs, (list, tuple)) or not legs:
        raise ValueError("at least one leg sensitivity is required")
    seen: set[tuple[str, str]] = set()
    grouped: dict[str, list[tuple[float, float | None]]] = {}
    for leg in legs:
        if not isinstance(leg, LegSensitivity) or not leg.leg_id or not leg.factor:
            raise ValueError("each sensitivity needs a leg and factor ID")
        identity = (leg.leg_id, leg.factor)
        if identity in seen:
            raise ValueError("duplicate leg-factor sensitivity")
        seen.add(identity)
        if leg.position_side not in ("LONG", "SHORT"):
            raise ValueError("position side must be LONG or SHORT")
        scale = ((1 if leg.position_side == "LONG" else -1) *
                 _number("quantity", leg.quantity, positive=True) *
                 _number("multiplier", leg.multiplier, positive=True))
        first = scale * _number("first sensitivity", leg.first)
        second = (None if leg.second is None else
                  scale * _number("second sensitivity", leg.second))
        grouped.setdefault(leg.factor, []).append((first, second))
    return {
        factor: AggregateSensitivity(
            _number("aggregate first", math.fsum(pair[0] for pair in items)),
            None if any(pair[1] is None for pair in items) else
            _number("aggregate second", math.fsum(pair[1] for pair in items)),
        )
        for factor, items in grouped.items()
    }
