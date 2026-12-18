"""Explicit variation-margin and funding cash flows for a futures position.

Marks and funding balances are caller-supplied. This is not an exchange
margin simulation or an inference of collateral, interest, or trade costs.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .pricing_analytic import _number
from .pricing_linear import LinearCashflow


@dataclass(frozen=True)
class FuturesMark:
    time: float
    settlement_price: float
    discount_factor: float


@dataclass(frozen=True)
class FundingPeriod:
    start_time: float
    end_time: float
    balance: float
    funding_spread: float
    discount_factor: float


@dataclass(frozen=True)
class FuturesPrice:
    variation_present_value: float
    funding_cost_present_value: float
    net_present_value: float
    variation_cashflows: tuple[LinearCashflow, ...]
    funding_cashflows: tuple[LinearCashflow, ...]


def price_futures_marks(
        marks: Sequence[FuturesMark], position_side: str, quantity: float,
        contract_multiplier: float,
        funding: Sequence[FundingPeriod] = ()) -> FuturesPrice:
    """Discount each observed mark change and separately specified funding.

    A positive funding balance incurs a cost; a negative one produces a
    credit. Spread uses simple interest on the supplied time fraction.
    """
    if not isinstance(marks, (list, tuple)) or len(marks) < 2:
        raise ValueError("at least two ordered futures marks are required")
    if not isinstance(funding, (list, tuple)):
        raise ValueError("funding periods must be a sequence")
    if position_side not in ("LONG", "SHORT"):
        raise ValueError("futures side must be LONG or SHORT")
    quantity = _number("quantity", quantity, positive=True)
    multiplier = _number("contract_multiplier", contract_multiplier,
                         positive=True)
    validated = []
    previous_time = -math.inf
    for mark in marks:
        if not isinstance(mark, FuturesMark):
            raise ValueError("marks must contain FuturesMark records")
        time = _number("mark time", mark.time, nonnegative=True)
        price = _number("settlement price", mark.settlement_price)
        discount = _number("discount factor", mark.discount_factor,
                           positive=True)
        if time <= previous_time:
            raise ValueError("futures mark times must strictly increase")
        validated.append((time, price, discount))
        previous_time = time
    sign = 1 if position_side == "LONG" else -1
    variation = []
    for previous, current in zip(validated, validated[1:]):
        amount = sign * (current[1] - previous[1]) * quantity * multiplier
        present_value = amount * current[2]
        if not math.isfinite(amount) or not math.isfinite(present_value):
            raise ValueError("variation margin exceeds finite range")
        variation.append(LinearCashflow(current[0], amount, present_value))
    funding_flows = []
    prior_end = validated[0][0]
    for period in funding:
        if not isinstance(period, FundingPeriod):
            raise ValueError("funding must contain FundingPeriod records")
        start = _number("funding start", period.start_time, nonnegative=True)
        end = _number("funding end", period.end_time, nonnegative=True)
        balance = _number("funding balance", period.balance)
        spread = _number("funding spread", period.funding_spread)
        discount = _number("funding discount", period.discount_factor,
                           positive=True)
        if start < prior_end or end <= start or end > validated[-1][0]:
            raise ValueError("funding periods must be ordered within marks")
        amount = balance * spread * (end - start)
        present_value = amount * discount
        if not math.isfinite(amount) or not math.isfinite(present_value):
            raise ValueError("funding cash flow exceeds finite range")
        funding_flows.append(LinearCashflow(end, amount, present_value))
        prior_end = end
    variation_pv = math.fsum(item.present_value for item in variation)
    funding_pv = math.fsum(item.present_value for item in funding_flows)
    net = variation_pv - funding_pv
    if not all(math.isfinite(value) for value in (variation_pv, funding_pv, net)):
        raise ValueError("futures present value exceeds finite range")
    return FuturesPrice(variation_pv, funding_pv, net, tuple(variation),
                        tuple(funding_flows))
