"""分录层：把计量结果翻译成借贷分录，并处理储备结转。

科目名称与编码来自 AccountMap，不再写死在代码里。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from .accounts import Account, AccountMap, DEFAULT_ACCOUNTS
from .models import (
    HedgeRelation,
    HedgeType,
    JournalEntry,
    JournalLine,
    Measurement,
    money,
)


def _line(account: Account, debit: Decimal = Decimal("0"), credit: Decimal = Decimal("0")) -> JournalLine:
    return JournalLine(account.name, debit=debit, credit=credit, code=account.code)


def _derivative_lines(amount: Decimal, account: Account) -> list[JournalLine]:
    if amount > 0:
        return [_line(account, debit=money(amount))]
    if amount < 0:
        return [_line(account, credit=money(-amount))]
    return []


def _component_lines(components: list[tuple[Account, Decimal]]) -> list[JournalLine]:
    lines: list[JournalLine] = []
    for account, amount in components:
        if amount > 0:
            lines.append(_line(account, credit=money(amount)))
        elif amount < 0:
            lines.append(_line(account, debit=money(-amount)))
    return lines


def _entry(no: str, as_of: date, summary: str, lines: list[JournalLine]) -> JournalEntry:
    entry = JournalEntry(no=no, entry_date=as_of, summary=summary, lines=tuple(lines))
    if not entry.balanced:
        raise ValueError(f"分录不平衡: {summary} 借 {entry.debit_total} 贷 {entry.credit_total}")
    return entry


def build(
    relation: HedgeRelation,
    measurement: Measurement,
    as_of: date,
    accounts: AccountMap | None = None,
) -> list[JournalEntry]:
    rel, m = relation, measurement
    accts = accounts or DEFAULT_ACCOUNTS

    if rel.type is HedgeType.FAIR_VALUE:
        entries: list[JournalEntry] = []
        if m.hedged_pnl != 0:
            pv = m.hedged_pnl
            item_account = Account("", rel.hedged.account)
            pl = accts["pl_fv"]
            if pv < 0:
                lines = [_line(pl, debit=money(-pv)), _line(item_account, credit=money(-pv))]
            else:
                lines = [_line(item_account, debit=money(pv)), _line(pl, credit=money(pv))]
            entries.append(_entry("记-01", as_of, "被套期项目公允价值变动", lines))
        if m.instrument_pnl != 0:
            fv = m.instrument_pnl
            lines = _derivative_lines(fv, accts["derivative"])
            pl = accts["pl_fv"]
            if fv > 0:
                lines.append(_line(pl, credit=money(fv)))
            else:
                lines.append(_line(pl, debit=money(-fv)))
            entries.append(_entry("记-02", as_of, "套期工具公允价值变动", lines))
        return entries

    if m.instrument_pnl == 0 and m.deferred_oci == 0 and m.cost_of_hedging_oci == 0:
        return []

    oci = accts["oci_ni"] if rel.type is HedgeType.NET_INVESTMENT else accts["oci_cash_flow"]
    pnl_account = accts["pl_net"] if rel.net_exposure else accts["pl_ineffective"]
    components = [
        (oci, m.deferred_oci),
        (accts["oci_cost"], m.cost_of_hedging_oci),
        (pnl_account, m.ineffective_pnl),
    ]
    lines = _derivative_lines(m.instrument_pnl, accts["derivative"]) + _component_lines(components)
    if not lines:
        return []
    return [_entry("记-01", as_of, "期末按公允价值重新计量套期工具", lines)]


def reclassify(
    reserve: Decimal,
    target: str,
    as_of: date,
    account: str | None = None,
    no: str = "记-02",
    accounts: AccountMap | None = None,
    oci_role: str = "oci_cash_flow",
    summary: str | None = None,
) -> JournalEntry | None:
    """结转储备。

    target = inventory：预期交易形成存货等非金融资产，储备转入初始成本
    target = pl：被套期现金流量影响损益的同期，储备转入当期损益
    reserve 为储备余额，正数表示贷方余额（递延利得）。
    """
    accts = accounts or DEFAULT_ACCOUNTS
    amount = money(reserve)
    if amount == 0:
        return None
    if target not in ("inventory", "pl"):
        raise ValueError("target 只能是 inventory 或 pl")

    oci = accts[oci_role]
    if target == "inventory":
        other = Account("", account) if account else accts["inventory"]
        default_summary = f"储备结转至{other.name}初始成本"
    else:
        other = accts["pl_reclass"]
        default_summary = "储备结转至当期损益"
    summary = summary or default_summary

    if amount > 0:
        lines = [_line(oci, debit=amount), _line(other, credit=amount)]
    else:
        lines = [_line(other, debit=money(-amount)), _line(oci, credit=money(-amount))]
    return _entry(no, as_of, summary, lines)


def release_unexpected(reserve: Decimal, as_of: date, accounts: AccountMap | None = None) -> JournalEntry | None:
    """预期交易不再发生时，累计储备全额转损益。"""
    return reclassify(reserve, "pl", as_of, no="记-03", accounts=accounts)
