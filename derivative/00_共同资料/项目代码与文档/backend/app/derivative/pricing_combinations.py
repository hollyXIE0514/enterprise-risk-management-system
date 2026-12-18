"""Aggregate already priced, explicit option legs without inventing ratios."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .pricing_analytic import _number


@dataclass(frozen=True)
class PricedLeg:
    leg_id: str
    position_side: str
    quantity: float
    contract_multiplier: float
    unit_price: float


def combine_leg_prices(legs: Sequence[PricedLeg]) -> float:
    """Return signed present value of named legs in a common currency/unit.

    The caller must separately verify unit, currency, expiry, settlement,
    and simultaneous execution compatibility before treating this as a
    complete strategy price.
    """
    if not isinstance(legs, (list, tuple)) or not legs:
        raise ValueError("at least one priced leg is required")
    ids: set[str] = set()
    values = []
    for leg in legs:
        if not isinstance(leg, PricedLeg) or not isinstance(leg.leg_id, str) or not leg.leg_id:
            raise ValueError("each leg needs an ID and a priced record")
        if leg.leg_id in ids:
            raise ValueError("duplicate leg ID")
        ids.add(leg.leg_id)
        if leg.position_side not in ("LONG", "SHORT"):
            raise ValueError("invalid position side")
        quantity = _number("quantity", leg.quantity, positive=True)
        multiplier = _number("contract_multiplier", leg.contract_multiplier,
                             positive=True)
        price = _number("unit_price", leg.unit_price, nonnegative=True)
        values.append((1 if leg.position_side == "LONG" else -1) *
                      quantity * multiplier * price)
    result = math.fsum(values)
    if not math.isfinite(result):
        raise ValueError("strategy price is not finite")
    return result
