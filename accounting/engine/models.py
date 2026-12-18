"""领域模型：套期关系、被套期项目、套期工具、估值。

金额统一用 Decimal，保留两位小数；比率保留四位小数。
套期比率 ratio = 套期工具数量 ÷ 被套期项目指定数量，即套保覆盖率，1.00 表示全额覆盖。
估值里的 instrument_fv / hedged_pv 指**本期变动额**，不是期末绝对公允价值。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Any


CENT = Decimal("0.01")
RATIO_STEP = Decimal("0.0001")


def money(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def ratio(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(RATIO_STEP, rounding=ROUND_HALF_UP)


class HedgeType(str, Enum):
    FAIR_VALUE = "fair_value"
    CASH_FLOW = "cash_flow"
    NET_INVESTMENT = "net_investment"

    @property
    def label(self) -> str:
        return {
            "fair_value": "公允价值套期",
            "cash_flow": "现金流量套期",
            "net_investment": "境外经营净投资套期",
        }[self.value]


class RiskType(str, Enum):
    FX = "fx"
    INTEREST_RATE = "interest_rate"
    COMMODITY = "commodity"
    CREDIT = "credit"

    @property
    def label(self) -> str:
        return {"fx": "外汇风险", "interest_rate": "利率风险", "commodity": "商品价格风险", "credit": "信用风险"}[self.value]


class ItemKind(str, Enum):
    ASSET = "asset"
    LIABILITY = "liability"
    FIRM_COMMITMENT = "firm_commitment"
    FORECAST = "forecast"
    NET_INVESTMENT = "net_investment"

    @property
    def label(self) -> str:
        return {
            "asset": "已确认资产",
            "liability": "已确认负债",
            "firm_commitment": "确定承诺",
            "forecast": "极可能发生的预期交易",
            "net_investment": "境外经营净投资",
        }[self.value]


class InstrumentKind(str, Enum):
    FORWARD = "forward"
    OPTION = "option"
    SWAP = "swap"
    FUTURES = "futures"
    NON_DERIVATIVE = "non_derivative"

    @property
    def label(self) -> str:
        return {
            "forward": "远期",
            "option": "期权",
            "swap": "互换",
            "futures": "期货",
            "non_derivative": "非衍生工具",
        }[self.value]


class Conclusion(str, Enum):
    EFFECTIVE = "effective"
    REBALANCE = "rebalance"
    TERMINATE = "terminate"

    @property
    def label(self) -> str:
        return {"effective": "有效", "rebalance": "需再平衡", "terminate": "应终止"}[self.value]


@dataclass(frozen=True)
class HedgedItem:
    ref: str
    description: str
    kind: ItemKind
    notional: Decimal
    currency: str
    maturity: date
    risk: RiskType
    account: str = "存货"
    is_probable: bool = True
    component: str = "整体"

    @classmethod
    def from_dict(cls, data: dict) -> "HedgedItem":
        return cls(
            ref=data["ref"],
            description=data.get("description", ""),
            kind=ItemKind(data["kind"]),
            notional=money(data["notional"]),
            currency=data.get("currency", "CNY"),
            maturity=date.fromisoformat(data["maturity"]),
            risk=RiskType(data["risk"]),
            account=data.get("account", "存货"),
            is_probable=bool(data.get("is_probable", True)),
            component=data.get("component", "整体"),
        )

    def __post_init__(self) -> None:
        if self.notional <= 0:
            raise ValueError(f"被套期项目名义金额必须大于零: {self.ref}")


@dataclass(frozen=True)
class HedgeInstrument:
    ref: str
    description: str
    kind: InstrumentKind
    notional: Decimal
    currency: str
    start: date
    end: date
    counterparty: str
    credit_rating: str = "AA"
    is_derivative: bool = True
    is_written_option: bool = False
    terms: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "HedgeInstrument":
        return cls(
            ref=data["ref"],
            description=data.get("description", ""),
            kind=InstrumentKind(data["kind"]),
            notional=money(data["notional"]),
            currency=data.get("currency", "CNY"),
            start=date.fromisoformat(data["start"]),
            end=date.fromisoformat(data["end"]),
            counterparty=data.get("counterparty", ""),
            credit_rating=data.get("credit_rating", "AA"),
            is_derivative=bool(data.get("is_derivative", True)),
            is_written_option=bool(data.get("is_written_option", False)),
            terms=data.get("terms") or {},
        )

    def __post_init__(self) -> None:
        if self.notional <= 0:
            raise ValueError(f"套期工具名义金额必须大于零: {self.ref}")
        if self.end <= self.start:
            raise ValueError(f"套期工具到期日必须晚于起始日: {self.ref}")


@dataclass
class HedgeRelation:
    id: str
    name: str
    entity: str
    type: HedgeType
    hedged: HedgedItem
    instrument: HedgeInstrument
    ratio: Decimal
    designated_on: date
    method: str = "美元抵销法"
    doc_complete: bool = True
    objective_unchanged: bool = True
    economic_relationship: bool = True
    credit_dominant: bool = False
    correlation: Decimal | None = None
    rebalancing_floor: Decimal = Decimal("0.80")
    rebalancing_cap: Decimal = Decimal("1.25")
    cost_of_hedging: bool = False
    net_exposure: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> "HedgeRelation":
        corr = data.get("correlation")
        return cls(
            id=data["id"],
            name=data["name"],
            entity=data.get("entity", ""),
            type=HedgeType(data["type"]),
            hedged=HedgedItem.from_dict(data["hedged"]),
            instrument=HedgeInstrument.from_dict(data["instrument"]),
            ratio=ratio(data["ratio"]),
            designated_on=date.fromisoformat(data["designated_on"]),
            method=data.get("method", "美元抵销法"),
            doc_complete=bool(data.get("doc_complete", True)),
            objective_unchanged=bool(data.get("objective_unchanged", True)),
            economic_relationship=bool(data.get("economic_relationship", True)),
            credit_dominant=bool(data.get("credit_dominant", False)),
            correlation=ratio(corr) if corr is not None else None,
            rebalancing_floor=ratio(data.get("rebalancing_floor", "0.80")),
            rebalancing_cap=ratio(data.get("rebalancing_cap", "1.25")),
            cost_of_hedging=bool(data.get("cost_of_hedging", False)),
            net_exposure=bool(data.get("net_exposure", False)),
        )

    def __post_init__(self) -> None:
        if self.ratio <= 0:
            raise ValueError(f"套期比率必须大于零: {self.id}")
        if self.designated_on > self.instrument.end:
            raise ValueError(f"指定日晚于工具到期日: {self.id}")


@dataclass(frozen=True)
class Valuation:
    as_of: date
    instrument_fv: Decimal
    hedged_pv: Decimal
    spot_component: Decimal | None = None

    @classmethod
    def from_dict(cls, data: dict) -> "Valuation":
        spot = data.get("spot_component")
        return cls(
            as_of=date.fromisoformat(data["as_of"]),
            instrument_fv=money(data["instrument_fv"]),
            hedged_pv=money(data["hedged_pv"]),
            spot_component=money(spot) if spot is not None else None,
        )

    @property
    def forward_points(self) -> Decimal | None:
        if self.spot_component is None:
            return None
        return money(self.instrument_fv - self.spot_component)


@dataclass(frozen=True)
class RuleResult:
    code: str
    label: str
    passed: bool
    detail: str
    severity: str = "fail"  # fail / warn / info


@dataclass(frozen=True)
class Effectiveness:
    economic: bool
    credit_ok: bool
    ratio_ok: bool
    offset: Decimal
    conclusion: Conclusion
    notes: tuple[str, ...] = ()


@dataclass
class Measurement:
    instrument_pnl: Decimal
    hedged_pnl: Decimal
    deferred_oci: Decimal
    ineffective_pnl: Decimal
    offset: Decimal
    carrying_adjustment: Decimal = Decimal("0.00")
    cost_of_hedging_oci: Decimal = Decimal("0.00")
    notes: tuple[str, ...] = ()

    @property
    def total_oci(self) -> Decimal:
        return money(self.deferred_oci + self.cost_of_hedging_oci)


@dataclass(frozen=True)
class JournalLine:
    account: str
    debit: Decimal = Decimal("0.00")
    credit: Decimal = Decimal("0.00")
    code: str = ""

    def __post_init__(self) -> None:
        if self.debit < 0 or self.credit < 0:
            raise ValueError("借贷金额不能为负，方向用借方/贷方表达")
        if self.debit and self.credit:
            raise ValueError("一条分录行不能同时有借方和贷方")


@dataclass(frozen=True)
class JournalEntry:
    no: str
    entry_date: date
    summary: str
    lines: tuple[JournalLine, ...]

    @property
    def debit_total(self) -> Decimal:
        return money(sum((line.debit for line in self.lines), Decimal("0")))

    @property
    def credit_total(self) -> Decimal:
        return money(sum((line.credit for line in self.lines), Decimal("0")))

    @property
    def balanced(self) -> bool:
        return self.debit_total == self.credit_total


@dataclass
class Case:
    relation: HedgeRelation
    valuation: Valuation
    expected: dict = field(default_factory=dict)
    title: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> "Case":
        return cls(
            relation=HedgeRelation.from_dict(data["relation"]),
            valuation=Valuation.from_dict(data["valuation"]),
            expected=data.get("expected", {}),
            title=data.get("title", ""),
        )
