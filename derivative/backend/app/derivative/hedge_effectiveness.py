"""Compare matched enterprise P&L and signed commodity quantities.

All scenario values, bucket mappings and unit conversions must be checked
upstream. This tool does not interpret contract directions or infer exposure.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .pricing_analytic import _number


@dataclass(frozen=True)
class HedgeScenario:
    scenario_id: str
    currency: str
    unhedged_net: float  # includes existing protections; excludes proposed hedge
    hedged_net: float    # same business and scenario, with proposed hedge and costs


@dataclass(frozen=True)
class HedgeEffect:
    currency: str
    worst_unhedged_loss: float
    worst_hedged_loss: float
    worst_loss_reduction: float
    favourable_average_surrendered: float | None


@dataclass(frozen=True)
class ExposureQuantity:
    bucket_id: str
    unit: str
    business_quantity: float
    existing_hedge_quantity: float
    new_hedge_quantity: float


@dataclass(frozen=True)
class ResidualQuantity:
    bucket_id: str
    unit: str
    residual_quantity: float


def _ids(values: Sequence[str], label: str, *, empty_ok: bool = False) -> tuple[str, ...]:
    if (not isinstance(values, (list, tuple)) or
            (not values and not empty_ok) or
            any(not isinstance(x, str) or not x for x in values) or
            len(set(values)) != len(values)):
        raise ValueError(f"{label} requires unique IDs")
    return tuple(values)


def compare_hedge_effect(
    rows: Sequence[HedgeScenario], frozen_scenario_ids: Sequence[str],
    extreme_ids: Sequence[str], favourable_ids: Sequence[str],
) -> HedgeEffect:
    """Report downside improvement and upside surrendered on frozen sets."""
    frozen = _ids(frozen_scenario_ids, "frozen scenarios")
    extreme = _ids(extreme_ids, "extreme scenarios")
    favourable = _ids(favourable_ids, "favourable scenarios", empty_ok=True)
    if not set(extreme) <= set(frozen) or not set(favourable) <= set(frozen):
        raise ValueError("comparison groups must be in the frozen set")
    if not isinstance(rows, (tuple, list)):
        raise ValueError("aligned scenario rows required")
    by_id = {}
    currency = None
    for row in rows:
        if (not isinstance(row, HedgeScenario) or
                not isinstance(row.scenario_id, str) or
                not row.scenario_id or row.scenario_id in by_id or
                not isinstance(row.currency, str) or not row.currency):
            raise ValueError("unique identified scenario rows are required")
        if currency is not None and row.currency != currency:
            raise ValueError("scenario currencies do not match")
        currency = row.currency
        by_id[row.scenario_id] = (
            _number("unhedged net", row.unhedged_net),
            _number("hedged net", row.hedged_net),
        )
    if set(by_id) != set(frozen):
        raise ValueError("scenario P&L must cover the exact frozen set")
    old_loss = max(max(0.0, -by_id[sid][0]) for sid in extreme)
    new_loss = max(max(0.0, -by_id[sid][1]) for sid in extreme)
    surrendered = (None if not favourable else math.fsum(
        max(0.0, by_id[sid][0] - by_id[sid][1]) for sid in favourable
    ) / len(favourable))
    assert currency is not None
    return HedgeEffect(currency, old_loss, new_loss,
                       _number("worst loss reduction", old_loss - new_loss),
                       None if surrendered is None else
                       _number("upside surrendered", surrendered))


def residual_quantities(
    records: Sequence[ExposureQuantity],
) -> tuple[ResidualQuantity, ...]:
    """Sum signed quantity in each caller-verified matching risk bucket."""
    if not isinstance(records, (tuple, list)) or not records:
        raise ValueError("exposure quantity buckets required")
    seen: set[str] = set()
    result = []
    for record in records:
        if (not isinstance(record, ExposureQuantity) or
                not isinstance(record.bucket_id, str) or not record.bucket_id or
                record.bucket_id in seen or
                not isinstance(record.unit, str) or not record.unit):
            raise ValueError("unique bucket ID and unit required")
        seen.add(record.bucket_id)
        total = math.fsum((
            _number("business quantity", record.business_quantity),
            _number("existing hedge quantity", record.existing_hedge_quantity),
            _number("new hedge quantity", record.new_hedge_quantity),
        ))
        result.append(ResidualQuantity(record.bucket_id, record.unit,
                                       _number("residual quantity", total)))
    return tuple(result)
