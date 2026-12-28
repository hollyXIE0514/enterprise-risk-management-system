"""Opt-in, synthetic multi-batch handoff. Never infer adoption from list order."""
from copy import deepcopy
from hashlib import sha256
import json
from math import isclose, isfinite

from .assembly import validate_pair
from .bundle_contract import ENVELOPE_IDENTITY_FIELDS
from .v1_bridge import bridge

TEST = "SYNTHETIC_TEST_ONLY"
PRODUCTS = {
    "FUTURE": "期货", "AMERICAN_CALL": "美式看涨", "AMERICAN_PUT": "美式看跌",
    "LISTED_COLLAR": "场内领口", "OTC_COLLAR": "场外领口",
    "OTC_ASIAN_CALL": "亚式看涨", "OTC_ASIAN_PUT": "亚式看跌",
    "OTC_BARRIER_CALL": "障碍看涨", "OTC_BARRIER_PUT": "障碍看跌",
}
SCENARIOS = ("FLAT", "UP", "DOWN", "UP_THEN_DOWN", "DOWN_THEN_UP", "SPOT_BASIS_UP", "SPOT_BASIS_DOWN")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return sha256(raw.encode()).hexdigest()


def seal(doc, prefix):
    doc["bundle_id"] = prefix + digest(doc)[:24]
    doc["content_hash"] = digest(doc)
    return doc


def verify(doc):
    check(doc["classification"] == TEST and
          doc["content_hash"] == digest({k: v for k, v in doc.items() if k != "content_hash"}), "仿真包摘要无效")


def risks(source):
    """Use real RiskCase ratio rules on available reported fields; do not invent form inputs."""
    from src.lib.similarity import red_line_status
    check(source["identity_status"] == "CONFIRMED" and source["outcome"] == "SUCCESS"
          and source["company_id"] == "HUNAN_YUNENG_SYNTHETIC_TEST_CASE"
          and source["profile"]["commodity"]["value"] == "碳酸锂"
          and source["risk_paths"][0]["direction_code"] == "INPUT_COST", "风险主体、商品或方向不匹配")
    end, bought, cost = [source["profile"][key] for key in
                         ("notional_end_100m", "notional_purchased_100m", "cost_total_100m")]
    check(all(item["unit"] == "亿元" and item["provenance"]["verification_status"] == "CHECKED"
              and item["provenance"]["source_type"] == "PUBLIC_SOURCE" and isfinite(item["value"]) for item in (end, bought, cost)) and cost["value"] > 0,
          "风险输入缺少已核验金额")
    row = dict(year=int(source["as_of"][:4]), c1=end["value"]/cost["value"], c2=bought["value"]/cost["value"],
               zero_disclosed=False, source_type="REAL")
    return dict(row, status=red_line_status([row]), source_id=source["bundle_id"], source_date=source["as_of"])


def field(value, unit="tonne"):
    return dict(value=value, unit=unit, field_status="USER_PROVIDED_UNCORROBORATED",
                provenance=dict(source_type="DEMO_ASSUMPTION", verification_method="分期台账确定性复算",
                                verification_status="CHECKED", reference_id="SYN-LEDGER", version="2.3"))


def derivative_hash(value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)
    return sha256(raw.encode()).hexdigest()


def assemble(source, result, selection=None):
    profile = result["profiles"]["BASE"]
    rules = result["evaluation_protocol"]
    inputs = result["inputs"]
    check(result["classification"] == inputs["classification"] == TEST and
          result["decision_method"] == "STRESS_COMPARISON_V1" and inputs["case_id"] == "RISKCASE_YUNENG_202606"
          and inputs["as_of"] == "2026-06-22" and source["as_of"] < inputs["as_of"], "不支持的仿真来源")
    check(derivative_hash(inputs) == result["input_hash"] and
          derivative_hash(dict(rules=rules, stress=result["stress_paths"])) == result["protocol_hash"],
          "计算输入或压力规则摘要无效")
    ids = profile["comparison_ids"]
    check(len(ids) == len(set(ids)) and "BASELINE" in ids and set(ids) == set(profile["comparison_contracts"])
          and profile["adopted_id"] is None, "比较集合异常")
    selected = profile["perspectives"].get(selection, selection)
    check(selection is None or selected in ids, "必须明确指定本轮可行的比较方案")
    recommendation = profile.get("recommendation_id")
    advice = result.get("advice") or {}
    if recommendation or "version" in advice:
        check(advice.get("version") in ("CONSTRAINED_PORTFOLIO_V2","CONSTRAINED_PORTFOLIO_V3",
                                        "CONSTRAINED_PORTFOLIO_V4","CONSTRAINED_PORTFOLIO_V5") and recommendation in ids
              and recommendation==advice.get("candidate") and profile.get("backup_id")==advice.get("backup"),
              "推荐与复核记录不匹配")
        choices = [recommendation] + ([advice["backup"]] if len(profile["ranking"])>1 else [])
        check(len(set(choices))==len(choices) and set(choices)==set(advice["audit"])
              and all(k in ids and k in profile["ranking"] and advice["audit"][k]["verified"] for k in choices),
              "推荐或备选未通过资格复核")
    focus = selected or recommendation or profile["reference_id"]
    check(focus in ids and set(rules["scenarios"]) == set(SCENARIOS), "缺失参考方案或压力情景")
    risk = risks(source)
    check(risk == inputs["riskcase_context"], "风险输入与计算快照不一致")
    identity = [source, result["input_hash"], result["protocol_hash"], selected, ids]
    review = result.get("pricing_assessment")
    if review is not None or "pricing_hash" in result:
        check(isinstance(review, dict) and review.get("version") in ("SYNTHETIC_MODEL_REVIEW_V1","SYNTHETIC_MODEL_REVIEW_V2")
              and review.get("input_hash") == result["input_hash"]
              and review.get("protocol_hash") == result["protocol_hash"]
              and derivative_hash(review) == result.get("pricing_hash"), "定价复核记录或来源摘要不符")
        marks = review["by_quote"]
        check(set(marks) == set(result["pricing_routes"]["by_quote"]) and
              set(result["quotes"]) == {k for k,v in marks.items() if v["status"] != "VALUATION_SUSPENDED"},
              "定价覆盖不完整")
        for trial in review["comparisons"]["BASE"].values():
            check(set(trial["options"]) == set(ids) and
                  trial["eligible"] == len(profile["ranking"]) + len(trial["added"]) - len(trial["removed"]),
                  "换模方案或可行集合不一致")
        identity.append(result["pricing_hash"])
    dynamic = result.get("dynamic_assessment")
    modern = advice.get("version") in ("CONSTRAINED_PORTFOLIO_V4","CONSTRAINED_PORTFOLIO_V5")
    if modern or dynamic is not None or "dynamic_hash" in result:
        check(isinstance(dynamic,dict) and dynamic.get("version")=="WINDOW_SENSITIVITY_V1"
              and dynamic.get("input_hash")==result["input_hash"]
              and dynamic.get("protocol_hash")==result["protocol_hash"]
              and derivative_hash(dynamic)==result.get("dynamic_hash")
              and set(dynamic["plans"])==set(ids) and set(dynamic["screen"])==set(profile["ranking"]),
              "分期敏感性或来源摘要不符")
        for key, windows in dynamic["plans"].items():
            legs = {leg["expiry"]:leg["quote_id"] for leg in profile["candidates"][key]["legs"]}
            check({d:w["before"] for d,w in windows.items()}==profile["residual_tonnes"]
                  and all(w["quote_id"]==legs.get(d) for d,w in windows.items()), "分期敞口或合约不符")
        if modern:
            option_ids = {k for k in ids if any(leg["product"]!="FUTURE" for leg in profile["candidates"][k]["legs"])}
            check(set(advice.get("pricing_views",{}))==option_ids, "定价研判与展示方案不符")
            views = advice.get("dynamic_views",{})
            check(set(views)==set(ids) and all(v in dynamic["plans"][k] for k,v in views.items()),
                  "分期意见与复核方案不符")
        identity.append(result["dynamic_hash"])
    if "advice" in result:
        check(result["advice"]["candidate"] in ids, "模型候选与本轮比较不符")
        identity.append(result["advice"])
    key = digest(identity)
    case = deepcopy(source)
    case.update(task_id="SYN-MB-"+key[:15], generation_id="GEN-"+key[:24], input_hash=key,
                classification=TEST, input_version=3, as_of=inputs["as_of"], riskcase_context=risk,
                as_of_provenance="合成台账评估日。企业资料原始基准日见 riskcase_context。",
                parent_bundle_id=source["bundle_id"], reference_ids=source["reference_ids"]+["SYN-LEDGER"])
    case.pop("bundle_id")
    case.pop("content_hash", None)
    commodity = source["risk_paths"][0]["commodity"]
    case["risk_paths"].append(dict(risk_path_id="SYN-OUTPUT", commodity=commodity,
        direction_code="OUTPUT_REVENUE", classification=TEST, business_link=dict(
            company_id=case["company_id"], reference_ids=["SYN-LEDGER"], allowed_wording="合成销售按窗口均价联动")))
    seal(case, "CASE-MB-")
    bundle = {k: case[k] for k in ENVELOPE_IDENTITY_FIELDS}
    bundle.update(kind="DerivativesBundle", producer_node="derivative", classification=TEST,
                  case_bundle_id=case["bundle_id"], as_of=case["as_of"], protocol=rules,
                  protocol_hash=result["protocol_hash"], selected_id=selected, focus_id=focus,
                  candidate_count=len(profile["candidates"]), eligible_count=len(profile["ranking"]),
                  exposures=[], proposals=[], model_runs=[], comparisons=[], model_status=result["market_model"]["status"],
                  sensitivity=profile["sensitive_scenarios"], reference_ids=["SYN-LEDGER"])
    exposures = {}
    if review is not None:
        bundle["pricing_hash"] = result["pricing_hash"]
    if dynamic is not None:
        bundle["dynamic_hash"] = result["dynamic_hash"]
    for day, net in sorted(profile["residual_tonnes"].items()):
        existing = profile["existing_sensitivity_tonnes"][day]
        gross = profile["spot_sensitivity_tonnes"][day] + profile["futures_priced_business_sensitivity_tonnes"][day]
        check(isclose(gross + existing, net) and net * existing <= 0 and net != 0, "净敞口方向或数量不平")
        path = case["risk_paths"][int(net > 0)]
        exp = dict(exposure_id="MB-"+day, risk_path_id=path["risk_path_id"], maturity=day,
                   direction=field(path["direction_code"], None), commodity_role=field(commodity, None),
                   quantity=field(abs(gross)), locked_quantity=field(0), open_quantity=field(abs(gross)),
                   hedge_existing=field(abs(existing)), unreconciled_quantity=field(0),
                   net_sensitive_tonnes=net, exposure_source_status="SYNTHETIC_PERIOD_SENSITIVITY")
        exposures[day] = exp
        bundle["exposures"].append(exp)
    for i, cid in enumerate(ids):
        row = profile["candidates"][cid]
        contract = profile["comparison_contracts"][cid]
        check(cid in profile["ranking"] and not row["issues"] and contract["candidate_id"] == cid,
              "候选超限或合同引用错配")
        check(set(row["stress_contributions_cny"]) == set(row["stress_peak_liquidity_cny"]) == set(SCENARIOS)
              and min(row["stress_contributions_cny"].values()) == row["worst_contribution_cny"]
              and max(row["stress_peak_liquidity_cny"].values()) == row["peak_cny"] <= rules["incremental_liquidity_budget_cny"]
              and row["net_paid_premium_budget_cny"] <= rules["premium_budget_cny"], "候选压力或预算不一致")
        seen = set()
        labels = []
        for j, leg in enumerate(row["legs"]):
            day, qty = leg["expiry"], leg["quantity_tonnes"]
            exp = exposures[day]
            net = exp["net_sensitive_tonnes"]
            components = [l for l in contract["legs"] if l["offer_id"] == leg["quote_id"]]
            if review is not None and leg["product"] != "FUTURE":
                mark = marks[leg["quote_id"]]
                check(mark["selected"] == "LOGNORMAL_FUTURES" and mark["selected"] in mark["models"],
                      "定价主模型不符")
                priced = mark["models"][mark["selected"]]
                check(priced["premium"] == leg["premium"] and len(priced["legs"]) == len(components)
                      and all(x["method"] == c["model"] and x["right"] == c["right"]
                              and x["strike"] == c["strike_cny_per_tonne"]
                              and isclose(x["price"]*x["sign"], c["model_value_per_tonne"], abs_tol=1e-7)
                              for x,c in zip(priced["legs"],components)), "定价复核与合约腿不符")
            check({k:v for k,v in leg.items() if k != "quantity_tonnes"} == result["quotes"][leg["quote_id"]],
                  "条款与报价不一致")
            check(day not in seen and net * leg["direction"] < 0 and 0 < qty <= abs(net)*rules["max_coverage"]+1e-9
                  and qty <= leg["capacity_tonnes"] and len(components) == 1 + int("sold_right" in leg)
                  and all(l["quantity_tonnes"] == qty and l["expiry"] == day and l["product"] == leg["product"]
                          for l in components), "方案方向、合约腿或吨数不符")
            seen.add(day)
            suffix = f"{i}-{j}"
            name = ("防跌" if net > 0 else "防涨") + PRODUCTS[leg["product"]]
            labels.append(name)
            bundle["proposals"].append(dict(proposal_id="P-"+suffix, candidate_id=cid,
                exposure_id=exp["exposure_id"], product_type=leg["product"], contract_id="T-"+suffix,
                model_run_id="M-"+suffix, branch_status="QUANTIFIED", structure=leg, components=components,
                label=name, terms_version="2.3"))
            bundle["model_runs"].append(dict(model_run_id="M-"+suffix, validation_status="CHECKED",
                market_as_of=case["as_of"], input_hash=key, classification=TEST, model_version=result["decision_method"],
                results=dict(notional=field(qty), stress_min=field(row["worst_contribution_cny"], "CNY"))))
        check(sum(len(x["components"]) for x in bundle["proposals"] if x["candidate_id"] == cid)
              == len(contract["legs"]), "存在未匹配的合约腿")
        check((cid == "BASELINE") == (not labels), "空合约与基准不一致")
        bundle["comparisons"].append(dict(id=cid, label="与".join(labels) or "不新增套保",
            views=[v for v, k in profile["perspectives"].items() if k == cid],
            **{k:row[k] for k in ("worst_contribution_cny", "peak_cny", "net_paid_premium_budget_cny",
                                 "stress_contributions_cny", "stress_peak_liquidity_cny", "risk_status",
                                 "p95_liquidity_cny", "liquidity_over_budget_frequency", "tail_shortfall_cny")}))
    seal(bundle, "MB-")
    check(not validate_pair(case, bundle), "基座配对校验失败")
    return case, bundle


def report_view(case, bundle, result, points, history_source):
    """Reuse case evidence mapping. Portfolio fields are never taken from proposals[0]."""
    verify(case)
    verify(bundle)
    check(not validate_pair(case, bundle), "基座交接不一致")
    check(bundle["protocol_hash"] == result["protocol_hash"] and points[-1][0] <= case["as_of"], "行情或规则错配")
    check(bundle.get("pricing_hash") == result.get("pricing_hash"), "报告定价版本不匹配")
    if "dynamic_hash" in bundle or "dynamic_assessment" in result or "dynamic_hash" in result:
        check(bundle.get("dynamic_hash")==result.get("dynamic_hash")==derivative_hash(result.get("dynamic_assessment")),
              "报告分期敏感性版本不匹配")
    if "pricing_hash" in bundle or "pricing_assessment" in result:
        check(derivative_hash(result.get("pricing_assessment")) == bundle.get("pricing_hash"),
              "报告定价复核内容与比较包不符")
    # Give the single-contract bridge only the evidence envelope.
    evidence = {**bundle, "proposals": [], "exposures": [], "model_runs": []}
    evidence.pop("comparisons")
    evidence.pop("selected_id")
    a, b = bridge(case, evidence, None)
    for doc in (a, b):
        doc["meta"].update(generation_id=case["generation_id"], input_hash=case["input_hash"],
                           classification=TEST, company_id=case["company_id"])
    from decimal import Decimal
    a["facts"] = [f for f in a["facts"] if type(f["value"]) in (int, float)]
    for f in a["facts"]:
        if f["unit"] == "亿元":
            f.update(value=str(Decimal(str(f["value"]))*10000), unit="万元", display_unit="万元")
        elif f["unit"] == "ratio":
            f["display_unit"] = "%"
    def val(x, unit="元", display="万元", precision=2):
        # Preserve every source decimal, including when a whole-yuan cap has zero cents.
        number = Decimal(str(x))
        scale = max(precision, -number.as_tuple().exponent)
        return dict(value=format(number, f".{scale}f"), unit=unit, display_unit=display, display_precision=precision,
                    source_type="CALCULATION", source_ref=bundle["bundle_id"], as_of=case["as_of"])
    def tonnes(q):
        return val(q, "吨", "吨", 0)
    def percent(q):
        return val(q, "ratio", "%", 2)
    p = result["profiles"]["BASE"]
    purchases = -sum(l["sensitivity_tonnes"] for l in p["business_legs"] if l["kind"] == "浮动采购成本")
    check(purchases > 0, "无浮动采购记录")
    a["risk_paths"][0].update(external_purchase_quantity=tonnes(purchases), exposure_quantity=tonnes(purchases),
                              open_quantity=tonnes(purchases), locked_quantity=tonnes(0))
    b["instrument"] = dict(instrument_id=bundle["bundle_id"], instrument_type="MULTIBATCH",
                           underlying="碳酸锂", legs=[], comparisons=bundle["proposals"])
    observed = result["inputs"]["observed_market"]
    def price(source):
        check(source["date"] == case["as_of"], "市场价格日期不一致")
        return dict(val(source["value"], "元/吨", "元/吨"), source_type="PUBLIC_SOURCE",
                    source_ref=source["sha256"] + "#" + source["cell"])
    b["market_snapshot"].update(as_of=case["as_of"], history_source=history_source,
        spot_price=price(observed["spot"]), futures_price=price(observed["future"]),
        implied_volatility=percent(result["inputs"]["quotes"]["implied_volatility"]),
        price_series=[dict(date=t, close=dict(value=v, unit="元/吨", source_ref="LC.GFE:"+t)) for t,v in points])
    b["design_rationale"] = dict(design_principle="按期限比较净敞口和固定情景，估值日后的行情仅供回放。")
    near, far = bundle["exposures"]
    risk = case["riskcase_context"]
    rules = bundle["protocol"]
    fields = dict(near=tonnes(abs(near["net_sensitive_tonnes"])), far=tonnes(abs(far["net_sensitive_tonnes"])),
                  existing=tonnes(far["hedge_existing"]["value"]), purchases=tonnes(purchases),
                  cap=val(rules["incremental_liquidity_budget_cny"]), premium_cap=val(rules["premium_budget_cny"]),
                  max_cover=percent(rules["max_coverage"]), target=val(rules["minimum_contribution_cny"]),
                  tail=percent(result["inputs"]["policy"]["tail_fraction"]),
                  end_ratio=percent(risk["c1"]), bought_ratio=percent(risk["c2"]),
                  total=val(bundle["candidate_count"], "无量纲", "无量纲", 0),
                  allowed=val(bundle["eligible_count"], "无量纲", "无量纲", 0))
    rows = []
    for i, row in enumerate(bundle["comparisons"]):
        prefix = f"plan{i}_"
        legs = [x for x in bundle["proposals"] if x["candidate_id"] == row["id"]]
        parts = []
        for j, leg in enumerate(legs):
            key = prefix + f"qty{j}"
            fields[key] = tonnes(leg["structure"]["quantity_tonnes"])
            parts.append(dict(name=leg["label"], quantity=key, period=leg["structure"]["expiry"]))
        fields[prefix+"worst"] = val(row["worst_contribution_cny"])
        fields[prefix+"peak"] = val(row["peak_cny"])
        fields[prefix+"premium"] = val(row["net_paid_premium_budget_cny"])
        if bundle["model_status"] == "READY":
            fields[prefix+"pctl"] = val(row["p95_liquidity_cny"])
            fields[prefix+"frequency"] = percent(row["liquidity_over_budget_frequency"])
            fields[prefix+"gap"] = val(row["tail_shortfall_cny"])
        rows.append(dict(prefix=prefix, id=row["id"], parts=parts, views=row["views"],
                         label=row["label"], risk=row["risk_status"]))
    focus = next(r for r in bundle["comparisons"] if r["id"] == bundle["focus_id"])
    baseline = next(r for r in bundle["comparisons"] if r["id"] == "BASELINE")
    params = dict(rows=rows, focus=focus["id"], selected=bundle["selected_id"], model=bundle["model_status"],
                  objective=rules["objective"], sensitivity=bundle["sensitivity"], red_line=risk["status"],
                  protocol_hash=bundle["protocol_hash"], source_hash=bundle["content_hash"])
    b["model_runs"] = [dict(run_type="PRICING", run_id="CALC-MULTI", market_as_of=case["as_of"],
                            parameters=params, numeric_fields=fields, validation_status="PASSED")]
    ordered = sorted((s for s in SCENARIOS if s != "FLAT"), key=baseline["stress_contributions_cny"].get)
    for i, s in enumerate(SCENARIOS):
        before = baseline["stress_contributions_cny"][s]
        after = focus["stress_contributions_cny"][s]
        category = "NEUTRAL" if s == "FLAT" else "OPTIMISTIC" if s in ordered[3:] else "PESSIMISTIC"
        b["model_runs"].append(dict(run_id=f"SCN-MB{i}", run_type="SCENARIO", scenario_type=category,
            conditional_label=s, scenario_status="COMPUTABLE", validation_status="PASSED",
            numeric_fields=dict(before=val(before), after=val(after), change=val(after-before),
                                funding=val(focus["stress_peak_liquidity_cny"][s]))))
    from .report_research import enrich
    enrich(case, bundle, result, a, b, val)
    return a, b
