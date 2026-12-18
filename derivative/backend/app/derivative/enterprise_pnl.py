"""Enterprise commodity P&L from checked, signed cash-flow components.

The baseline includes existing protection. PREMIUM, FEE and FUNDING are
incremental new-strategy cash flows; costs of existing protection must be
included as signed EXISTING_PROTECTION flows. The caller must provide the
whole scoped commodity business cash-flow basis. Future values are scenario
P&L, not realized profit. No business amount or cost is inferred here.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from .cashflow_ledger import CATEGORIES, Cashflow, validate_cashflows
from .pricing_analytic import _number


@dataclass(frozen=True)
class EnterprisePnl:
    currency: str
    category_totals: Mapping[str, float]
    baseline_net: float
    adopted_net: float
    incremental_change: float


def calculate_enterprise_pnl(flows: Sequence[Cashflow]) -> EnterprisePnl:
    """Separate current enterprise baseline from adopted-strategy net P&L."""
    checked, currency = validate_cashflows(flows)
    if not any(flow.category == "BUSINESS" for flow in checked):
        raise ValueError("business cash flow is required; missing is not zero")
    totals = {
        category: _number("category total", math.fsum(
            flow.amount for flow in checked if flow.category == category))
        for category in sorted(CATEGORIES)
    }
    baseline = _number("baseline net", math.fsum((
        totals["BUSINESS"], totals["EXISTING_PROTECTION"])))
    adopted = _number("adopted net", math.fsum(totals.values()))
    incremental = _number("incremental change", adopted - baseline)
    return EnterprisePnl(currency, MappingProxyType(totals), baseline,
                         adopted, incremental)
