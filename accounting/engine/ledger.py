"""台账层：储备滚动、分录平衡校验、公允价值套期账面调整的摊销。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from .models import JournalEntry, money


@dataclass(frozen=True)
class RollForward:
    opening: Decimal
    additions: Decimal
    reclassified: Decimal
    closing: Decimal

    @property
    def consistent(self) -> bool:
        return money(self.opening + self.additions - self.reclassified) == self.closing


def rollforward(opening: Decimal, additions: Decimal, reclassified: Decimal) -> RollForward:
    opening, additions, reclassified = money(opening), money(additions), money(reclassified)
    return RollForward(
        opening=opening,
        additions=additions,
        reclassified=reclassified,
        closing=money(opening + additions - reclassified),
    )


@dataclass(frozen=True)
class EntryCheck:
    balanced: bool
    debit_total: Decimal
    credit_total: Decimal
    entry_count: int


def check_entries(entries: list[JournalEntry]) -> EntryCheck:
    debit = sum((e.debit_total for e in entries), Decimal("0"))
    credit = sum((e.credit_total for e in entries), Decimal("0"))
    return EntryCheck(
        balanced=money(debit) == money(credit) and all(e.balanced for e in entries),
        debit_total=money(debit),
        credit_total=money(credit),
        entry_count=len(entries),
    )


def amortize(adjustment: Decimal, rate_per_period: Decimal, periods: int) -> list[dict]:
    """按实际利率法摊销公允价值套期形成的账面价值调整。

    把调整额视为一笔按 effective rate 分期收回（或偿付）的金额，
    每期摊销额 = 年金 - 当期利息。仅用于演示，正式实现应重算实际利率。
    """
    if periods <= 0:
        raise ValueError("期数必须大于零")
    adj = money(adjustment)
    r = Decimal(str(rate_per_period))
    if adj == 0:
        return []

    if r == 0:
        payment = money(adj / periods)
    else:
        factor = Decimal("1") - (Decimal("1") + r) ** (-periods)
        payment = money(adj * r / factor)

    schedule = []
    opening = adj
    for period in range(1, periods + 1):
        interest = money(opening * r)
        amortization = money(payment - interest)
        if period == periods:
            amortization = opening
        closing = money(opening - amortization)
        schedule.append(
            {
                "period": period,
                "opening": opening,
                "interest": interest,
                "amortization": amortization,
                "closing": closing,
            }
        )
        opening = closing
    return schedule
