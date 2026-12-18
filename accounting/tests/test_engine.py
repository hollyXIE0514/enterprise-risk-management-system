"""计算内核的回归测试。

运行：
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import sys
import unittest
from copy import deepcopy
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import (  # noqa: E402
    HedgeRelation,
    Valuation,
    amortize,
    assess_effectiveness,
    build,
    build_report,
    check_eligibility,
    check_entries,
    is_eligible,
    measure,
    reclassify,
    release_unexpected,
    rollforward,
)
from engine.models import Case, Conclusion, money  # noqa: E402

CASES = ROOT / "cases"


def load_case(name: str) -> Case:
    raw = json.loads((CASES / name).read_text(encoding="utf-8"), parse_float=Decimal, parse_int=Decimal)
    return Case.from_dict(raw)


BASE = {
    "id": "T-001",
    "name": "测试关系",
    "entity": "测试主体",
    "type": "cash_flow",
    "hedged": {
        "ref": "SO-1",
        "description": "预期销售收款",
        "kind": "forecast",
        "notional": 1000000,
        "currency": "USD",
        "maturity": "2027-01-31",
        "risk": "fx",
        "is_probable": True,
    },
    "instrument": {
        "ref": "FX-1",
        "description": "远期结汇",
        "kind": "forward",
        "notional": 1000000,
        "currency": "USD",
        "start": "2026-11-02",
        "end": "2027-01-31",
        "counterparty": "中国银行",
        "credit_rating": "AA+",
    },
    "ratio": 1.0,
    "designated_on": "2026-11-02",
    "method": "美元抵销法",
    "correlation": 0.98,
}


def make(**overrides) -> HedgeRelation:
    data = deepcopy(BASE)
    data.update(overrides)
    return HedgeRelation.from_dict(data)


def val(fv, pv, spot=None, as_of="2026-12-31") -> Valuation:
    data = {"as_of": as_of, "instrument_fv": fv, "hedged_pv": pv}
    if spot is not None:
        data["spot_component"] = spot
    return Valuation.from_dict(data)


class CaseTests(unittest.TestCase):
    def test_cf_export(self):
        case = load_case("case_cf_export.json")
        m = measure(case.relation, case.valuation)
        self.assertEqual(m.deferred_oci, Decimal("30000.00"))
        self.assertEqual(m.ineffective_pnl, Decimal("1000.00"))
        self.assertEqual(m.offset, Decimal("0.9677"))
        self.assertEqual(assess_effectiveness(case.relation, case.valuation).conclusion, Conclusion.EFFECTIVE)
        entries = build(case.relation, m, case.valuation.as_of)
        self.assertEqual(len(entries), 1)
        self.assertEqual(len(entries[0].lines), 3)
        self.assertTrue(entries[0].balanced)

    def test_ir_swap(self):
        case = load_case("case_ir_swap.json")
        m = measure(case.relation, case.valuation)
        self.assertEqual(m.deferred_oci, Decimal("400000.00"))
        self.assertEqual(m.ineffective_pnl, Decimal("20000.00"))
        self.assertEqual(m.offset, Decimal("0.9524"))

    def test_fv_copper(self):
        case = load_case("case_fv_copper.json")
        m = measure(case.relation, case.valuation)
        self.assertEqual(m.deferred_oci, Decimal("0.00"))
        self.assertEqual(m.ineffective_pnl, Decimal("-70000.00"))
        self.assertEqual(m.carrying_adjustment, Decimal("-1250000.00"))
        entries = build(case.relation, m, case.valuation.as_of)
        self.assertEqual(len(entries), 2)
        self.assertEqual(sum(len(e.lines) for e in entries), 4)
        self.assertTrue(all(e.balanced for e in entries))
        self.assertEqual(check_entries(entries).debit_total, Decimal("2430000.00"))

    def test_cost_of_hedging(self):
        case = load_case("case_cost_of_hedging.json")
        m = measure(case.relation, case.valuation)
        self.assertEqual(m.deferred_oci, Decimal("30000.00"))
        self.assertEqual(m.cost_of_hedging_oci, Decimal("1000.00"))
        self.assertEqual(m.ineffective_pnl, Decimal("0.00"))
        self.assertEqual(m.total_oci, Decimal("31000.00"))
        self.assertEqual(m.offset, Decimal("1.0000"))
        entries = build(case.relation, m, case.valuation.as_of)
        self.assertEqual(len(entries[0].lines), 3)

    def test_ratio_drift(self):
        case = load_case("case_ratio_drift.json")
        results = check_eligibility(case.relation)
        ratio_rule = next(r for r in results if r.code == "R06")
        self.assertTrue(ratio_rule.passed is False)
        self.assertEqual(ratio_rule.severity, "warn")
        self.assertTrue(is_eligible(results))
        eff = assess_effectiveness(case.relation, case.valuation)
        self.assertEqual(eff.conclusion, Conclusion.REBALANCE)
        self.assertFalse(eff.ratio_ok)


class RuleTests(unittest.TestCase):
    def test_written_option_blocked(self):
        data = deepcopy(BASE["instrument"])
        data["kind"] = "option"
        data["is_written_option"] = True
        rel = make(instrument=data)
        results = check_eligibility(rel)
        self.assertFalse(is_eligible(results))
        self.assertFalse(next(r for r in results if r.code == "R01").passed)

    def test_non_derivative_only_fx(self):
        data = deepcopy(BASE["instrument"])
        data["kind"] = "non_derivative"
        data["is_derivative"] = False
        rel = make(instrument=data, type="fair_value")
        rel.hedged = type(rel.hedged)(
            ref="INV-1", description="铜存货", kind=rel.hedged.kind, notional=Decimal("500"),
            currency="CNY", maturity=date(2026, 12, 31), risk=rel.hedged.risk.__class__("commodity"),
        )
        results = check_eligibility(rel)
        self.assertFalse(next(r for r in results if r.code == "R01").passed)

    def test_forecast_not_probable(self):
        hedged = deepcopy(BASE["hedged"])
        hedged["is_probable"] = False
        results = check_eligibility(make(hedged=hedged))
        self.assertFalse(is_eligible(results))
        self.assertFalse(next(r for r in results if r.code == "R02").passed)

    def test_designation_after_start(self):
        results = check_eligibility(make(designated_on="2026-11-03"))
        self.assertFalse(next(r for r in results if r.code == "R03").passed)

    def test_ratio_mismatch(self):
        instrument = deepcopy(BASE["instrument"])
        instrument["notional"] = 800000
        results = check_eligibility(make(instrument=instrument))
        self.assertFalse(next(r for r in results if r.code == "R05").passed)

    def test_missing_document(self):
        results = check_eligibility(make(doc_complete=False))
        self.assertFalse(next(r for r in results if r.code == "R04").passed)


class MeasurementTests(unittest.TestCase):
    def test_same_direction_terminates(self):
        rel = make()
        valuation = val(100, 100)
        eff = assess_effectiveness(rel, valuation)
        self.assertFalse(eff.economic)
        self.assertEqual(eff.conclusion, Conclusion.TERMINATE)
        m = measure(rel, valuation)
        self.assertEqual(m.deferred_oci, Decimal("0.00"))
        self.assertEqual(m.ineffective_pnl, Decimal("100.00"))

    def test_negative_fair_value(self):
        rel = make()
        valuation = val(-31000, 30000)
        m = measure(rel, valuation)
        self.assertEqual(m.deferred_oci, Decimal("-30000.00"))
        self.assertEqual(m.ineffective_pnl, Decimal("-1000.00"))
        entry = build(rel, m, valuation.as_of)[0]
        accounts = {(line.account, line.debit, line.credit) for line in entry.lines}
        self.assertIn(("其他综合收益——现金流量套期储备", Decimal("30000.00"), Decimal("0.00")), accounts)
        self.assertIn(("衍生金融工具", Decimal("0.00"), Decimal("31000.00")), accounts)
        self.assertTrue(entry.balanced)

    def test_zero_valuation(self):
        rel = make()
        valuation = val(0, 0)
        m = measure(rel, valuation)
        self.assertEqual(m.offset, Decimal("0.0000"))
        self.assertEqual(m.deferred_oci, Decimal("0.00"))
        self.assertEqual(build(rel, m, valuation.as_of), [])

    def test_effective_capped_by_hedged_item(self):
        rel = make()
        m = measure(rel, val(50000, -30000))
        self.assertEqual(m.deferred_oci, Decimal("30000.00"))
        self.assertEqual(m.ineffective_pnl, Decimal("20000.00"))


class PostingTests(unittest.TestCase):
    def test_reclass_to_inventory(self):
        entry = reclassify(Decimal("30000"), "inventory", date(2027, 1, 31), account="存货")
        self.assertEqual(entry.lines[0].account, "其他综合收益——现金流量套期储备")
        self.assertEqual(entry.lines[0].debit, Decimal("30000.00"))
        self.assertEqual(entry.lines[1].account, "存货")
        self.assertEqual(entry.lines[1].credit, Decimal("30000.00"))

    def test_reclass_to_pl(self):
        entry = reclassify(Decimal("30000"), "pl", date(2027, 1, 31))
        self.assertEqual(entry.lines[1].account, "当期损益——套期储备结转")
        self.assertEqual(entry.lines[1].credit, Decimal("30000.00"))

    def test_release_unexpected_reserve(self):
        entry = release_unexpected(Decimal("-12000"), date(2027, 1, 31))
        self.assertEqual(entry.lines[0].account, "当期损益——套期储备结转")
        self.assertEqual(entry.lines[0].debit, Decimal("12000.00"))
        self.assertTrue(entry.balanced)

    def test_rollforward(self):
        roll = rollforward(Decimal("0"), Decimal("30000"), Decimal("0"))
        self.assertEqual(roll.closing, Decimal("30000.00"))
        self.assertTrue(roll.consistent)
        roll2 = rollforward(Decimal("30000"), Decimal("5000"), Decimal("12000"))
        self.assertEqual(roll2.closing, Decimal("23000.00"))

    def test_amortize_zero_rate(self):
        schedule = amortize(Decimal("100000"), Decimal("0"), 4)
        self.assertEqual(len(schedule), 4)
        self.assertEqual(schedule[0]["amortization"], Decimal("25000.00"))
        self.assertEqual(schedule[-1]["closing"], Decimal("0.00"))

    def test_amortize_with_rate(self):
        schedule = amortize(Decimal("100000"), Decimal("0.05"), 4)
        self.assertEqual(schedule[-1]["closing"], Decimal("0.00"))
        total = sum(row["amortization"] for row in schedule)
        self.assertEqual(money(total), Decimal("100000.00"))
        self.assertGreater(schedule[0]["interest"], Decimal("0"))

    def test_report_balanced(self):
        case = load_case("case_cf_export.json")
        report = build_report(case.relation, case.valuation)
        self.assertTrue(report["eligible"])
        self.assertTrue(report["checks"]["balanced"])
        self.assertEqual(report["checks"]["entry_count"], 1)


if __name__ == "__main__":
    unittest.main()
