"""Explicit settlement cash flows for forwards and linear commodity swaps.

This tool values terminal or periodic price-difference payments. It does not
model futures variation margin, collateral, funding, delivery or tax cash
flows; those require separately verified contract and RiskCase inputs.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .pricing_analytic import _number


@dataclass(frozen=True)
class LinearPeriod:
    payment_time: float
    receive_price: float
    pay_price: float
    quantity: float
    contract_multiplier: float
    discount_factor: float


@dataclass(frozen=True)
class LinearCashflow:
    payment_time: float
    amount: float
    present_value: float


@dataclass(frozen=True)
class LinearPrice:
    present_value: float
    cashflows: tuple[LinearCashflow, ...]


def price_linear_periods(periods: Sequence[LinearPeriod],
                         position_side: str) -> LinearPrice:
    """Value each explicit receive-minus-pay price difference and sum PVs.

    Price, quantity and multiplier units must be compatible and all cash
    flows must share a reporting currency before the caller invokes this.
    ``RECEIVE_FIRST`` receives the first price index; ``PAY_FIRST`` reverses
    the economic side without changing contract data.
    """
    if not isinstance(periods, (list, tuple)) or not periods:
        raise ValueError("at least one linear settlement period is required")
    if position_side not in ("RECEIVE_FIRST", "PAY_FIRST"):
        raise ValueError("invalid linear position side")
    sign = 1 if position_side == "RECEIVE_FIRST" else -1
    previous_time = -math.inf
    cashflows = []
    for period in periods:
        if not isinstance(period, LinearPeriod):
            raise ValueError("each period must be a LinearPeriod")
        payment_time = _number("payment_time", period.payment_time,
                               nonnegative=True)
        if payment_time < previous_time:
            raise ValueError("payment times must be ordered")
        previous_time = payment_time
        receive_price = _number("receive_price", period.receive_price)
        pay_price = _number("pay_price", period.pay_price)
        quantity = _number("quantity", period.quantity, positive=True)
        multiplier = _number("contract_multiplier", period.contract_multiplier,
                             positive=True)
        discount = _number("discount_factor", period.discount_factor,
                           positive=True)
        amount = sign * (receive_price - pay_price) * quantity * multiplier
        present_value = amount * discount
        if not math.isfinite(amount) or not math.isfinite(present_value):
            raise ValueError("linear cash flow is not finite")
        cashflows.append(LinearCashflow(payment_time, amount, present_value))
    total = math.fsum(item.present_value for item in cashflows)
    if not math.isfinite(total):
        raise ValueError("linear present value is not finite")
    return LinearPrice(total, tuple(cashflows))


def price_forward_settlement(forward_price: float, delivery_price: float,
                             quantity: float, contract_multiplier: float,
                             discount_factor: float, payment_time: float,
                             position_side: str) -> LinearPrice:
    """Value one future dated forward settlement, not daily futures margin."""
    if position_side not in ("LONG", "SHORT"):
        raise ValueError("forward side must be LONG or SHORT")
    period = LinearPeriod(payment_time, forward_price, delivery_price,
                          quantity, contract_multiplier, discount_factor)
    side = "RECEIVE_FIRST" if position_side == "LONG" else "PAY_FIRST"
    return price_linear_periods((period,), side)
