"""Turn code-owned, explicitly dated payoff events into signed cash flows.

The caller must map verified RiskCase terms to event rules, observed values,
payment dates and any premium. This does not infer contract calendars, early
exercise, physical delivery, or event-state semantics from a product name.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from .cashflow_ledger import Cashflow, validate_cashflows
from .pricing_analytic import _number
from .pricing_path import _path


@dataclass(frozen=True)
class SettlementEvent:
    event_id: str
    source_id: str
    observe_through: int
    payment_date: date
    position_side: str
    quantity: float
    multiplier: float
    payoff_rule: Callable[[tuple[float, ...]], float]


@dataclass(frozen=True)
class PremiumEvent:
    event_id: str
    source_id: str
    payment_date: date
    signed_amount: float


def settle_payoff_events(
    observed_levels: Sequence[float], observation_dates: Sequence[date],
    events: Sequence[SettlementEvent], currency: str, *,
    premiums: Sequence[PremiumEvent] = (),
) -> tuple[Cashflow, ...]:
    """Evaluate each event on its observed prefix and date its payment."""
    levels = _path(observed_levels)
    if (not isinstance(observation_dates, (list, tuple)) or
            len(observation_dates) != len(levels) or
            any(type(day) is not date for day in observation_dates) or
            any(left >= right for left, right in
                zip(observation_dates, observation_dates[1:]))):
        raise ValueError("one strictly ordered observation date per level required")
    if (not isinstance(events, (list, tuple)) or
            not isinstance(premiums, (list, tuple)) or
            not events and not premiums or
            not isinstance(currency, str) or not currency):
        raise ValueError("explicit events, premiums and currency required")
    flows = []
    prior_index = -1
    for event in events:
        if not isinstance(event, SettlementEvent):
            raise ValueError("settlement event record required")
        index = event.observe_through
        if (type(index) is not int or index < 0 or index >= len(levels) or
                index < prior_index):
            raise ValueError("observation prefix must be ordered and in the path")
        prior_index = index
        if (type(event.payment_date) is not date or
                event.payment_date < observation_dates[index]):
            raise ValueError("payment must follow the observed payoff event")
        if event.position_side not in ("LONG", "SHORT") or not callable(
                event.payoff_rule):
            raise ValueError("explicit side and code-owned payoff rule required")
        signed = 1 if event.position_side == "LONG" else -1
        amount = (signed * _number("quantity", event.quantity, positive=True) *
                  _number("multiplier", event.multiplier, positive=True) *
                  _number("payoff", event.payoff_rule(levels[:index + 1])))
        if not math.isfinite(amount):
            raise ValueError("settlement amount is not finite")
        flows.append(Cashflow(event.event_id, event.source_id,
                              event.payment_date, currency, "NEW_STRATEGY",
                              amount))
    for premium in premiums:
        if not isinstance(premium, PremiumEvent):
            raise ValueError("premium event record required")
        flows.append(Cashflow(premium.event_id, premium.source_id,
                              premium.payment_date, currency, "PREMIUM",
                              _number("signed premium", premium.signed_amount)))
    validated, _ = validate_cashflows(tuple(flows))
    return validated
