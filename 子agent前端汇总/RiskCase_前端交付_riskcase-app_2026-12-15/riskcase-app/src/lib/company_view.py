"""企业视图（案例库 Wiki 页 / 相似度点阵图的数据层）——确定性，零 LLM。

- company_card: 列表卡片（含 C1/C2 覆盖率与红线状态）
- company_detail: 企业 Wiki 详情（档案 + 指标 + 缺口 + 相似企业 top N）
- scatter_from_result: 分析结果 → 点阵图数据（X=相似度总分，Y=C1 覆盖率，
  按采纳分级着色，含目标企业锚点）

覆盖率口径（与引擎一致，不插补）：
- 真实企业 = deriv_notes 最新年度名义金额 ÷ financials 同年度营业成本；
- 仿真企业 = companies.json derived_check 预计算覆盖率；
- 红线判读复用 similarity.RED_LINES 阈值。
"""
from __future__ import annotations

from src.lib.analyze import CompanyForm, judge_exposure, _inject_market_e, score_match, rank_matches
from src.lib.similarity import RED_LINES


def _red_line(c1, c2) -> str:
    """按 RED_LINES 阈值判读红线状态（与引擎同口径）。"""
    if c1 is None and c2 is None:
        return "unknown"
    low_hit = (c1 is not None and c1 < RED_LINES["c1_low"]) or \
              (c2 is not None and c2 < RED_LINES["c2_low"])
    high_hit = (c1 is not None and c1 > RED_LINES["c1_high"]) or \
               (c2 is not None and c2 > RED_LINES["c2_high"])
    if low_hit:
        return "hit_low"
    if high_hit:
        return "hit_high"
    return "clear"


def _ratio(a, b):
    if a is None or b is None or b <= 0:
        return None
    return a / b


def _deriv_latest(company_id: str, store: dict) -> dict | None:
    rows = [r for r in (store.get("deriv_notes") or [])
            if r.get("company_id") == company_id]
    return max(rows, key=lambda r: r.get("year") or 0) if rows else None


def _fin_by_year(company_id: str, year, store: dict) -> dict | None:
    return next((r for r in (store.get("financials") or [])
                 if r.get("company_id") == company_id and r.get("year") == year), None)


def coverage_of(company: dict, store: dict) -> dict:
    """企业覆盖率（C1/C2）与红线状态；缺数据如实返回 None。

    口径优先级：真实企业先按 deriv/financials 复算；不可算而库内有
    derived_check 时用仿真替代值（coverage_simulated=True，UI 标注
    "仿真"）；仿真企业 derived_check 天然为仿真。
    """
    dc = company.get("derived_check") or {}
    simulated = False
    if company.get("source_type") == "DEMO_ASSUMPTION" and dc:
        c1, c2 = dc.get("C1_end_coverage"), dc.get("C2_turnover_coverage")
        simulated = True
    else:
        deriv = _deriv_latest(company["company_id"], store) or {}
        year = deriv.get("year")
        fin = _fin_by_year(company["company_id"], year, store) or {}
        c1 = _ratio(deriv.get("notional_end_100m"), fin.get("cost_total_100m"))
        c2 = _ratio(deriv.get("notional_purchased_100m"), fin.get("cost_total_100m"))
        if (c1 is None or c2 is None) and dc:
            # 真实企业缺失覆盖率 → 仿真替代（显式标注，负责人 2026-12-08 口径）
            c1 = dc.get("C1_end_coverage") if c1 is None else c1
            c2 = dc.get("C2_turnover_coverage") if c2 is None else c2
            simulated = dc.get("derived_check_source", "DEMO_ASSUMPTION") == "DEMO_ASSUMPTION"
    return {"c1": c1, "c2": c2, "year": (company.get("period") or None),
            "red_line_status": _red_line(c1, c2), "coverage_simulated": simulated}


def company_card(company: dict, store: dict) -> dict:
    cov = coverage_of(company, store)
    return {"company_id": company.get("company_id"),
            "company_name": company.get("company_name"),
            "commodity": company.get("commodity"),
            "direction_code": company.get("direction_code"),
            "main_business": company.get("main_business"),
            "period": company.get("period"),
            "source_type": company.get("source_type"),
            "c1": cov["c1"], "c2": cov["c2"],
            "coverage_simulated": cov["coverage_simulated"],
            "red_line_status": cov["red_line_status"]}


def _form_of(company: dict, store: dict) -> CompanyForm:
    """企业档案 → CompanyForm（model_construct：库内缺口如实保留 None，不插补）。"""
    ind = company.get("indicators") or {}
    deriv = _deriv_latest(company["company_id"], store) or {}
    fin = _fin_by_year(company["company_id"], deriv.get("year"), store) or {}
    direction = "买入" if company.get("direction_code") == "INPUT_COST" else "卖出"
    return CompanyForm.model_construct(
        company_id=company.get("company_id"), company_name=company.get("company_name"),
        commodity=company.get("commodity"), main_business=company.get("main_business"),
        as_of=company.get("period"), direction=direction,
        lithium_dependence=ind.get("A4_lithium_dependence"),
        lithium_cost_ratio=ind.get("B1_lithium_cost_ratio"),
        revenue_100m=ind.get("B2_revenue_100m"),
        procurement_mode=ind.get("B3_procurement_mode"),
        notional_end_100m=deriv.get("notional_end_100m"),
        notional_purchased_100m=deriv.get("notional_purchased_100m"),
        futures_ratio=ind.get("C3_futures_ratio"),
        hedge_years_disclosed=ind.get("C4_years_disclosed"),
        hedge_years_required=ind.get("C4_years_required"),
        debt_ratio=ind.get("D1_debt_ratio"), gross_margin=ind.get("D2_gross_margin"),
        ocf_to_revenue=ind.get("D3_ocf_to_revenue"),
        cost_total_100m=fin.get("cost_total_100m"))


def company_detail(company_id: str, store: dict, top_n: int = 4) -> dict | None:
    """企业 Wiki 详情：档案 + 指标 + 缺口 + 相似企业 top N（确定性算分）。"""
    company = next((c for c in (store.get("companies") or [])
                    if c.get("company_id") == company_id), None)
    if company is None:
        return None
    cov = coverage_of(company, store)
    ind = company.get("indicators") or {}

    # 相似企业：以本企业为目标的引擎评分（自匹配剔除）
    form = _form_of(company, store)
    exp = judge_exposure(form)
    _inject_market_e(exp, store)
    ranked = [score_match(exp["target"], c, store)
              for c in (store.get("companies") or []) if c.get("company_id") != company_id]
    # match_id 内嵌的是代码前缀（company_id 去 .SZ/.SH 后缀），与引擎 split_matches 同键
    comp_by_code = {str(c.get("company_id") or "").split(".")[0]: c
                    for c in (store.get("companies") or [])}
    similar = []
    for m in rank_matches(ranked)[:top_n]:
        mid = m.get("match_id") or ""
        other = next((comp_by_code[c] for c in comp_by_code if f"-REF-{c}-" in mid), None)
        if other is None:
            continue
        # 动作文案净化：内部术语"进 case_records"不面向用户
        action = (m.get("action") or "").replace("，进 case_records 首位", "")                                                  .replace("，进 case_records", "")
        similar.append({"company_id": other.get("company_id"),
                        "company_name": other.get("company_name"),
                        "source_type": other.get("source_type"),
                        "score": m.get("total_score"), "band": m.get("band"),
                        "red_line_status": m.get("red_line_status"),
                        "action": action})

    gaps = [g for g in (company.get("data_gaps") or []) if isinstance(g, str)]
    if company.get("source_type") == "DEMO_ASSUMPTION":
        gaps.append("本企业档案为仿真数据（DEMO_ASSUMPTION），数值不得作为真实结论引用")
    fin = _fin_by_year(company_id, (company.get("period") and
                    int(str(company.get("period"))[:4])) or None, store) or {}
    metrics = {"c1": cov["c1"], "c2": cov["c2"],
               "red_line_status": cov["red_line_status"],
               "coverage_simulated": cov["coverage_simulated"],
               "revenue_100m": ind.get("B2_revenue_100m"),
               "commodity_cost_ratio": ind.get("B1_lithium_cost_ratio"),
               "procurement_mode": ind.get("B3_procurement_mode"),
               "futures_ratio": ind.get("C3_futures_ratio"),
               "hedge_years_disclosed": ind.get("C4_years_disclosed"),
               "hedge_years_required": ind.get("C4_years_required"),
               "debt_ratio": ind.get("D1_debt_ratio"),
               "gross_margin": ind.get("D2_gross_margin"),
               "ocf_to_revenue": ind.get("D3_ocf_to_revenue"),
               "e1_price_percentile": ind.get("E1_price_percentile"),
               "e2_vol_percentile": ind.get("E2_vol_percentile"),
               "e3_basis_rate": ind.get("E3_basis_rate"),
               "cost_total_100m": fin.get("cost_total_100m")}
    return {"company_id": company.get("company_id"),
            "company_name": company.get("company_name"),
            "commodity": company.get("commodity"),
            "direction_code": company.get("direction_code"),
            "main_business": company.get("main_business"),
            "period": company.get("period"),
            "source_type": company.get("source_type"),
            "a4_dependence": ind.get("A4_lithium_dependence"),
            "hedge_registration": company.get("hedge_registration"),
            "hedging_verified": company.get("hedging_verified"),
            "overview": company.get("overview"),
            "overview_source": company.get("overview_source"),
            "overview_image": company.get("overview_image"),
            "metrics": metrics,
            "data_gaps": gaps,
            "similar": similar}


def scatter_from_result(result: dict, store: dict | None = None) -> list[dict]:
    """分析结果 → 点阵图数据点（采纳分级着色 + 覆盖率仿真标记）。"""
    adoption_map: dict[str, str] = {}
    for key, adoption in (("referenceable", "referenceable"),
                          ("not_referenceable", "not_referenceable"),
                          ("background", "background")):
        for e in (result.get(key) or []):
            if e.get("company_id"):
                adoption_map[e["company_id"]] = adoption
    comp_by_id = {c.get("company_id"): c for c in ((store or {}).get("companies") or [])}
    by_mid = {m.get("match_id"): m for m in (result.get("matches") or [])}
    dots: list[dict] = []
    for cid, adoption in adoption_map.items():
        entry = next((e for e in (result.get("referenceable") or [])
                      + (result.get("not_referenceable") or [])
                      + (result.get("background") or [])
                      if e.get("company_id") == cid), {})
        comp = comp_by_id.get(cid)
        cov = coverage_of(comp, store or {}) if comp else {
            "c1": None, "c2": None, "red_line_status": None, "coverage_simulated": False}
        m = by_mid.get(entry.get("match_id"), {}) if entry else {}
        iv = m.get("indicator_values") or {}
        dots.append({"company_id": cid,
                     "company_name": (entry.get("company_name") or cid),
                     "score": entry.get("total_score"), "band": entry.get("band"),
                     "red_line_status": entry.get("red_line_status"),
                     "adoption": adoption,
                     "insufficient": entry.get("insufficient") is True,
                     "c1": cov["c1"], "c2": cov["c2"],
                     "c1_simulated": cov["coverage_simulated"],
                     "d1": (iv.get("D1") or {}).get("case"),
                     "d2": (iv.get("D2") or {}).get("case"),
                     "d3": (iv.get("D3") or {}).get("case"),
                     "e1": (iv.get("E1") or {}).get("case"),
                     "e2": (iv.get("E2") or {}).get("case"),
                     "e3": (iv.get("E3") or {}).get("case"),
                     "a3": (iv.get("A3") or {}).get("case"),
                     "a4": (iv.get("A4") or {}).get("case")})
    exp = result.get("exposure") or {}
    if exp:
        dots.append({"company_id": exp.get("company_id"),
                     "company_name": (exp.get("company_name") or "本企业"),
                     "score": 1.0, "band": "TARGET", "red_line_status": exp.get("red_line_status"),
                     "adoption": "target", "insufficient": False,
                     "c1": exp.get("c1"), "c2": exp.get("c2"), "c1_simulated": False})
    return dots
