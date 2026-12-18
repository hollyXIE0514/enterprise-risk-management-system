"""Validate and calculate seven standard, explicitly supplied option-leg forms.

These rules classify a named standard shape. A term sheet with another ratio
or payoff is still representable as an explicit combination, but must not be
mislabelled as one of these standard forms.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .pricing_analytic import _number, _right
from .pricing_combinations import PricedLeg, combine_leg_prices


@dataclass(frozen=True)
class StrategyLeg:
    leg_id: str
    right: str
    strike: float
    position_side: str
    quantity: float
    contract_multiplier: float
    unit_price: float
    underlying_ref: str
    expiry_ref: str
    settlement_ref: str
    currency: str


@dataclass(frozen=True)
class StrategyPrice:
    present_value: float
    leg_present_values: tuple[float, ...]


def _same_amount(a: StrategyLeg, b: StrategyLeg, ratio: float = 1) -> bool:
    return math.isclose(a.quantity * a.contract_multiplier,
                        ratio * b.quantity * b.contract_multiplier,
                        rel_tol=1e-12, abs_tol=0)


def _validate(code: str, legs: Sequence[StrategyLeg]) -> tuple[StrategyLeg, ...]:
    if code not in {"STRADDLE", "STRANGLE", "STRIP", "STRAP",
                    "BUTTERFLY_SPREAD", "BULL_SPREAD", "BEAR_SPREAD"}:
        raise ValueError("unknown named strategy")
    if not isinstance(legs, (list, tuple)) or len(legs) not in (2, 3):
        raise ValueError("named strategy needs two or three explicit legs")
    legs = tuple(legs)
    ids = set()
    for leg in legs:
        if not isinstance(leg, StrategyLeg):
            raise ValueError("each strategy leg needs typed terms")
        if not isinstance(leg.leg_id, str) or not leg.leg_id or leg.leg_id in ids:
            raise ValueError("strategy leg IDs must be unique")
        ids.add(leg.leg_id)
        _right(leg.right)
        _number("strike", leg.strike)
        _number("quantity", leg.quantity, positive=True)
        _number("contract_multiplier", leg.contract_multiplier, positive=True)
        _number("unit_price", leg.unit_price, nonnegative=True)
        if leg.position_side not in ("LONG", "SHORT"):
            raise ValueError("unknown option leg side")
        for ref in (leg.underlying_ref, leg.expiry_ref,
                    leg.settlement_ref, leg.currency):
            if not isinstance(ref, str) or not ref:
                raise ValueError("leg context references must be explicit")
    for attribute in ("underlying_ref", "expiry_ref", "settlement_ref", "currency"):
        if len({getattr(leg, attribute) for leg in legs}) != 1:
            raise ValueError("strategy legs have incompatible contract context")
    if code in {"STRADDLE", "STRANGLE", "STRIP", "STRAP"}:
        if len(legs) != 2 or {leg.right for leg in legs} != {"CALL", "PUT"}:
            raise ValueError("strategy needs one call and one put")
        if len({leg.position_side for leg in legs}) != 1:
            raise ValueError("call and put sides must match")
        call = next(leg for leg in legs if leg.right == "CALL")
        put = next(leg for leg in legs if leg.right == "PUT")
        if code == "STRANGLE":
            if not put.strike < call.strike or not _same_amount(put, call):
                raise ValueError("standard strangle needs ordered strikes and equal amounts")
        else:
            if call.strike != put.strike:
                raise ValueError("strategy legs need a common strike")
            ratio = {"STRADDLE": (1, 1), "STRIP": (2, 1),
                     "STRAP": (1, 2)}[code]
            if not (_same_amount(put, call, ratio[0] / ratio[1])):
                raise ValueError("strategy amounts do not match the named ratio")
    elif code == "BUTTERFLY_SPREAD":
        if len(legs) != 3 or len({leg.right for leg in legs}) != 1:
            raise ValueError("butterfly needs three same-right legs")
        low, middle, high = sorted(legs, key=lambda leg: leg.strike)
        if not (low.strike < middle.strike < high.strike and
                math.isclose(middle.strike - low.strike,
                             high.strike - middle.strike,
                             rel_tol=1e-12, abs_tol=0) and
                low.position_side == high.position_side and
                middle.position_side != low.position_side and
                _same_amount(low, high) and
                _same_amount(middle, low, 2)):
            raise ValueError("butterfly strikes, sides or amounts are inconsistent")
    else:
        if len(legs) != 2 or len({leg.right for leg in legs}) != 1:
            raise ValueError("bull/bear spread needs two same-right legs")
        low, high = sorted(legs, key=lambda leg: leg.strike)
        required_low = "LONG" if code == "BULL_SPREAD" else "SHORT"
        required_high = "SHORT" if required_low == "LONG" else "LONG"
        if not (low.strike < high.strike and
                low.position_side == required_low and
                high.position_side == required_high and
                _same_amount(low, high)):
            raise ValueError("spread strikes, sides or amounts are inconsistent")
    return legs


def price_named_strategy(code: str, legs: Sequence[StrategyLeg]) -> StrategyPrice:
    """Sum code-priced premiums after checking the named economic leg form."""
    checked = _validate(code, legs)
    priced = tuple(PricedLeg(leg.leg_id, leg.position_side, leg.quantity,
                             leg.contract_multiplier, leg.unit_price)
                   for leg in checked)
    total = combine_leg_prices(priced)
    leg_values = tuple((1 if leg.position_side == "LONG" else -1) *
                       leg.quantity * leg.contract_multiplier * leg.unit_price
                       for leg in checked)
    return StrategyPrice(total, leg_values)


def strategy_payoff_at_expiry(code: str, legs: Sequence[StrategyLeg],
                              fixing_price: float) -> float:
    """Return signed gross expiry payoff, excluding initial option premiums."""
    checked = _validate(code, legs)
    fixing = _number("fixing_price", fixing_price)
    values = [((1 if leg.position_side == "LONG" else -1) *
               leg.quantity * leg.contract_multiplier *
               max(_right(leg.right) * (fixing - leg.strike), 0.0))
              for leg in checked]
    total = math.fsum(values)
    if not math.isfinite(total):
        raise ValueError("strategy expiry payoff is not finite")
    return total
