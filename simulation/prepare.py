"""Build a fresh, traceable futures sub-bundle from the frozen synthetic batch."""
from copy import deepcopy
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "orchestrator"
DROP = BASE / "docs/d0/deliveries"
ADAPTER = DROP / "2026-12-07-b-def-delivery/delivery"
CASE_PATH = DROP / "2026-12-07-a-complete-package/CaseAnalysisBundle_SYN_TASK_001_SYN_COMPLETE_GENERATION_002.json"
HISTORY = ROOT / "derivative/RiskCase_data/01_原始资料/行情数据/LC.GFE_日行情_主力连续_2023-07-21_2026-11-09_2026_11_09.xlsx"
TEST = "SYNTHETIC_TEST_ONLY"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return Path(path).read_text(encoding="utf-8-sig")


def save(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return Path(path).resolve()


def digest_file(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def frozen_riskcase():
    data = CASE_PATH.read_bytes()
    require(sha256(data).hexdigest() == "920558a4c67707ff4eb395d36d2677d2e08399dbc34a39c8c419e5d0b7c20b0e", "冻结风险包已变化")
    return json.loads(data)


def calculate():
    # Load the original batch adapter and Derivative's own pricing code. Its
    # imports expect the flat bundle_contract.py and derivative/backend on sys.path.
    previous = sys.path[:]
    from orchestrator.backend.app.assembly import validate_pair

    case = json.loads(read(CASE_PATH))
    try:
        sys.path[:0] = [str(ADAPTER), str(BASE / "backend/app")]
        import derive_v1 as batch
        full = batch.build_bundle(case, "all-products", ROOT / "derivative")
    finally:
        sys.path[:] = previous
    require(full["classification"] == TEST and not validate_pair(case, full), "原始配对包未通过契约")
    proposals = [p for p in full["proposals"] if p["branch_status"] == "QUANTIFIED"]
    require(len(proposals) == 1 and proposals[0]["product_type"] == batch.FUTURE,
            "该仿真只允许一条已量化期货分支")
    selected = deepcopy(full)
    selected["proposals"] = deepcopy(proposals)
    selected["model_runs"] = [m for m in selected["model_runs"]
                              if m["model_run_id"] == proposals[0]["model_run_id"]]
    model, = selected["model_runs"]
    exp, = selected["exposures"]
    require(model["validation_status"] == "CHECKED" and model["classification"] == TEST
            and exp["direction"]["value"] == "INPUT_COST", "需要已核验的采购期货仿真")
    params = model["parameters"]
    a, b = params["marks"]
    q = params["quantity_tonnes"]
    require(q == proposals[0]["contract_terms"]["notional"] and params["discount_factor"] == 1
            and params["synthetic_mark_dates"][-1] == model["market_as_of"] == case["as_of"],
            "合约数量、折现或估值日不匹配")
    # DEF-B5 only for this two-mark, un-discounted synthetic purchase hedge.
    pv = model["results"]["variation_present_value"]
    require(pv["unit"] == "CNY" and pv["value"] == (b-a)*q, "独立复算不一致")
    model["results"].update(instrument_fv=pv.copy(), hedged_pv=dict(pv, value=-pv["value"]))
    for key in ("bundle_id", "content_hash"):
        selected.pop(key)
    selected["reference_ids"].append(full["bundle_id"])
    selected["bundle_id"] = "DEF-SIM-" + batch.digest(selected)[:32]
    selected["content_hash"] = batch.digest(selected)
    batch.validate_delivery(case, selected)
    require(not validate_pair(case, selected), "选中方案未通过契约")
    return case, full, selected


def history(cutoff):
    """Background chart only. Do not replace the two simulated settlement marks."""
    book = load_workbook(HISTORY, read_only=True, data_only=True)
    try:
        rows = book.active.iter_rows(values_only=True)
        headers = list(next(rows))
        idx = [headers.index(k) for k in ("代码", "日期", "收盘价(元)")]
        points = []
        for row in rows:
            code, day, close = (row[i] for i in idx)
            if code != "LC.GFE" or not isinstance(day, datetime) or day.date() > cutoff:
                continue
            require(isinstance(close, (int, float)) and close > 0, "主连收盘价缺失")
            points.append((day.date().isoformat(), close))
    finally:
        book.close()
    points.sort()
    require(len(points) >= 21 and len({t for t, _ in points}) == len(points), "历史价格不足或日期重复")
    return points[-60:]


def report_inputs(case, part, count):
    from orchestrator.backend.app.v1_bridge import bridge
    a, b = bridge(case, part, None)
    model, = part["model_runs"]
    params = model["parameters"]
    start, end = params["marks"]
    exposure, = part["exposures"]
    def quantity(key):
        item = exposure[key]
        require(item["unit"] == "tonne", "数量单位不匹配")
        return Decimal(str(item["value"]))

    gross, locked, opened, existing = map(quantity, ("quantity", "locked_quantity", "open_quantity", "hedge_existing"))
    eligible = opened - existing
    q = Decimal(str(params["quantity_tonnes"]))
    require(gross == locked+opened and 0 < q <= eligible <= opened <= gross, "敞口分解不成立")
    source = model["model_run_id"]
    def field(value, unit="吨", display=None, digits=0, ref=source):
        return dict(value=str(value), unit=unit, display_unit=display or unit, display_precision=digits,
                    source_type="CALCULATION", source_ref=ref, as_of=model["market_as_of"])

    # Non-numeric descriptions stay in the original bundle. Never coerce them to zero.
    a["facts"] = [f for f in a["facts"] if type(f["value"]) in (int, float)]
    for fact in a["facts"]:
        if fact["unit"] == "亿元":
            fact.update(value=str(Decimal(str(fact["value"]))*10000), unit="万元", display_unit="万元")
        elif fact["unit"] == "ratio":
            fact["display_unit"] = "%"
    pricing, = b["model_runs"]
    nums = pricing["numeric_fields"]
    for key, item in model["results"].items():
        require(item["unit"] == "CNY" and float(item["value"]).is_integer(), "仅支持整元合成盯市")
        nums[key] = field(item["value"], "元")
    for key, value in dict(gross=gross, locked=locked, opened=opened, existing=existing, eligible=eligible,
                           notional_quantity=q, residual=eligible-q).items():
        nums[key] = field(value, ref=exposure["exposure_id"] if key != "notional_quantity" else source)
    nums.update(entry_mark=field(start, "元/吨"), end_mark=field(end, "元/吨"),
                eligible_ratio=field(q/eligible, "ratio", "%", 2))
    b["meta"]["candidate_scope"] = {"evaluated":1, "suspended":count-1, "parent":part["reference_ids"][-1]}
    coverage = field(q/gross, "ratio", "%", 2)
    a["risk_paths"][0]["coverage_ratio"] = coverage
    b["model_runs"].append(dict(run_type="CHECK", check_type="COVERAGE", check_id="CHK-COVERAGE",
                                run_id="CHK-COVERAGE", coverage_ratio=coverage,
                                uncovered_quantity=field(gross-q), validation_status="PASSED"))
    # Symmetric shocks around entry, with frictionless matching spot/futures moves.
    # Only the unprotected procurement is included; exclude locked and existing hedges.
    spread = abs(end-start)
    require(0 < spread < start and end > start, "该案例仅支持采购端合成上涨盯市")
    for kind, price in (("OPTIMISTIC", start-spread), ("NEUTRAL", start), ("PESSIMISTIC", start+spread)):
        before, payoff = price*eligible, (price-start)*q
        after = before-payoff
        def cash(value):
            return field(value, "元", "万元", 2)
        b["model_runs"].append(dict(
            run_id="SCN-"+kind, run_type="SCENARIO", scenario_type=kind, scenario_status="COMPUTABLE",
            classification=TEST, validation_status="PASSED", conditional_label="期现同幅，忽略费用、基差与保证金",
            numeric_fields=dict(terminal_price=field(price, "元/吨"), unhedged_cashflow=cash(before),
                                futures_payoff=cash(payoff), hedged_cashflow=cash(after), cost_saving=cash(before-after))))
    points = history(date.fromisoformat(model["market_as_of"]))
    b["market_snapshot"].update(
        history_source={"path":HISTORY.relative_to(ROOT).as_posix(), "sha256":digest_file(HISTORY),
                        "role":"historical_context_only", "first":points[0][0], "last":points[-1][0]},
        price_series=[{"date":t, "close":{"value":v, "unit":"元/吨", "source_ref":"LC.GFE:"+t}} for t,v in points])
    for doc in (a, b):
        doc["meta"].update(generation_id=case["generation_id"], input_hash=case["input_hash"], classification=TEST)
    return a, b
