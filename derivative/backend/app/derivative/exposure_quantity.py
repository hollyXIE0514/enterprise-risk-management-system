"""Conservative quantity partition for one business leg.

The unfixed part is only a pre-net business quantity. Inventory, pass-through,
natural offsets, existing hedges, timing and basis remain separate checks.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class QuantityPartition:
    status: str
    unfixed_quantity: float | None
    unit: str | None
    gap_codes: tuple[str, ...]


def _quantity(value: float | None, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite nonnegative number")
    try:
        finite = math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        finite = False
    if not finite or value < 0:
        raise ValueError(f"{name} must be a finite nonnegative number")
    return float(value)


def partition_unfixed_quantity(
    total: float | None,
    locked: float | None,
    *,
    total_unit: str | None,
    locked_unit: str | None,
) -> QuantityPartition:
    """Return the not-yet-fixed part, never a net exposure or hedge target."""
    total = _quantity(total, "total")
    locked = _quantity(locked, "locked")
    if total is not None and locked is not None and locked > total:
        raise ValueError("locked quantity exceeds total business quantity")
    total_unit_known = isinstance(total_unit, str) and bool(total_unit.strip())
    locked_unit_known = isinstance(locked_unit, str) and bool(locked_unit.strip())
    if (total is not None and locked is not None and
            total_unit_known and locked_unit_known and
            total_unit != locked_unit):
        raise ValueError("quantity units differ")
    gaps = []
    if total is None:
        gaps.append("TOTAL_QUANTITY_UNKNOWN")
    if locked is None:
        gaps.append("LOCKED_QUANTITY_UNKNOWN")
    if not total_unit_known or not locked_unit_known:
        gaps.append("UNIT_UNKNOWN")
    if gaps:
        return QuantityPartition("INPUT_GAP", None, None, tuple(gaps))
    return QuantityPartition("DETERMINED", total - locked, total_unit, ())
