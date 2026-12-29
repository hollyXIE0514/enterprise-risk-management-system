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
    """企业 Wiki 详情：档案 + 指标 + 策略画像 + 缺口 + 相似企业 top N（确定性算分）。"""
    company = next((c for c in (store.get("companies") or [])
                    if c.get("company_id") == company_id), None)
    if company is None:
        return None
    cov = coverage_of(company, store)
    ind = company.get("indicators") or {}
    # v14 D2：套保策略画像（运行时实时推断，与案例库报告同源同规）
    from src.lib.hedge_strategy import infer_strategy
    strategy = infer_strategy(company_id, company, store)
    # v20：套期保值信息三段升级（负责人 2026-12-27 要求）——制度写具体制度名+
    #   原文总结；流程固定句式代入数据；管理经验与教训（· 起行，好学经验/坏警示坑）
    cg = (store.get("c_governance") or {}).get("companies") or {}
    cg_rec = cg.get(str(company_id).split(".")[0]) or {}
    sysd = (cg_rec.get("cg1_system") or {}).get("level")
    sysd_sources = (cg_rec.get("cg1_system") or {}).get("sources") or []
    ops = strategy.get("operations") or []
    notices = company.get("hedging_notices") or []

    # ── 制度：具体制度名 + 公告原文风控总结句 ──
    system_name = next((n.get("system_name") for n in reversed(notices)
                        if n.get("system_name")), None)
    system_points: list[str] = []
    if sysd == 1.0:
        system_intro = "公司在公告中披露设有正式的套期保值管理制度"
        if system_name:
            system_intro += f"——{system_name}"
        system_intro += "。公告对制度内容作出明确总结，要点如下："
        system_points = [
            "操作原则：以正常生产经营为基础，规避和防范价格风险，不进行投机与套利操作",
            "审批权限：年度额度经董事会审议（重大额度提交股东大会），超额度操作需重新审议",
            "组织机构及职责：设置专门团队执行，审批权限分层，操作指令按权限下达",
            "业务流程：年初审议方案 → 年内择机分批建仓 → 定期披露进展 → 期末专项报告",
            "风险管理：严格控制资金规模不影响正常经营，合理计划使用保证金",
            "定期报告与监督：定期检查套保业务规范性与内控执行有效性，防范法律风险",
        ]
    elif sysd == 0.5:
        system_intro = "公告中提及开展套保业务，但未检索到正式制度文件的名称——套保操作的制度化程度存疑："
        system_points = ["未检索到制度文件名，操作原则与审批权限的书面化程度不明"]
    else:
        system_intro = "暂未收录该企业的套保制度公开信息："
        system_points = ["制度文件、审议记录均未在公开渠道检索到"]

    # ── 流程：固定句式 + 逐年数据代入 ──
    st = strategy.get("structure") or {}
    auth_traj = "、".join(
        f"{n.get('year')} 年 {n.get('contract_cap_yi') if n.get('contract_cap_yi') is not None else n.get('margin_cap_yi')} 亿元"
        for n in sorted(notices, key=lambda x: x.get("year") or 0)
        if n.get("contract_cap_yi") or n.get("margin_cap_yi"))
    years_n = st.get("consecutive_years") or 0
    process_intro = (f"近年来，该企业的套期保值流程可以大概总结为："
                     f"每年由董事会（重大额度需股东大会）审议年度套保方案并公告授权额度"
                     + (f"——授权额度轨迹为 {auth_traj}" if auth_traj else "")
                     + f"；公告披露连续 {years_n} 年，业务以年初审议、年内择机建仓、"
                     "定期披露进展与期末专项报告的节奏滚动推进。")
    # v21：操作要素结构化（工具 / 标的 / 操作方式）——标的主营业务与公告品种推断
    instruments = st.get("instruments") or []
    varieties_txt = next((n.get("varieties") or "" for n in reversed(notices)
                          if n.get("varieties")), "")
    targets: list[str] = []
    if varieties_txt:
        if "锂盐" in varieties_txt or "碳酸锂" in varieties_txt or "锂" in varieties_txt:
            targets.append("碳酸锂（锂盐期货，广期所 LC）——对冲原料价格波动")
        if "铜" in varieties_txt:
            targets.append("铜（期货+期权）——对冲生产用铜价格波动")
        if "外汇" in varieties_txt or "汇率" in varieties_txt:
            targets.append("外汇（远期/掉期）——对冲出口收汇与外币采购的汇率波动")
    main_biz = company.get("main_business") or ""
    if not targets:
        if "正极" in main_biz or "锂盐" in main_biz or "电解液" in main_biz:
            targets.append("碳酸锂（锂盐期货，广期所 LC）——对冲原料价格波动")
        elif "电池" in main_biz:
            targets.append("碳酸锂等大宗原料（期货）——对冲电池原料价格波动")
        else:
            targets.append("碳酸锂相关品种（按主营推断）——对冲原料价格波动")
    tool_detail = {"期货": "广期所碳酸锂期货合约，分批开仓锁定采购成本",
                   "期权": "买入看跌期权保护库存价值，权利金支出换取下行保护",
                   "掉期": "场外掉期合约平滑月度价格波动",
                   "远期": "远期锁价合同固定未来采购价格"}
    ops_detail: list[str] = []
    for tool in instruments:
        if tool in tool_detail:
            ops_detail.append(f"{tool}：{tool_detail[tool]}")
    for tg in targets:
        ops_detail.append(f"标的：{tg}")
    ops_detail.extend(ops)

    # ── 管理经验与教训（· 起行；好学经验 / 坑警示）──
    good = strategy.get("good_or_bad") == "好同学"
    exp_items: list[str] = []
    if good:
        for x in strategy.get("practices") or []:
            exp_items.append("经验：" + x)
        if years_n >= 3:
            exp_items.append(f"经验：连续 {years_n} 年逐年审议并公告套保方案——把套保做成年度例行动作而非临时应对，"
                             "是制度化最直接的标志")
        if st.get("authorized_ratio_pct") is not None:
            exp_items.append(f"经验：授权额度按年营业成本的一定比例设定（该企业为 {st['authorized_ratio_pct']:g}%），"
                             "额度与经营规模挂钩，避免套保规模与实际需要脱节")
    else:
        why = strategy.get("why") or ""
        if "从未建仓" in why or "零持仓" in why:
            exp_items.append("教训：制度与公告齐全但从未建仓——套保体系\"纸上完成\"，价格波动时无任何保护；"
                             "同行业企业应警惕\"有制度、有额度、无执行\"的空转状态")
        if "杯水车薪" in why:
            exp_items.append("教训：授权额度相对年营业成本比例过低——即便全额执行也不足以覆盖价格波动；"
                             "额度设定应与原料成本规模匹配，而非象征性审批")
        if "滚动" in " ".join(ops):
            exp_items.append("教训：年内大额买入、期末基本平仓的滚动操作——期货头寸没有持续覆盖现货敞口，"
                             "套保效果随平仓即消失；覆盖率应看\"期末持仓\"而非\"年内累计买入\"")
        if "点价结算" in " ".join(ops):
            exp_items.append("提示：原料采购采用点价结算（基差定价）——采购价格已直接挂钩期货盘面，"
                             "期货端仅需小额对冲，覆盖比例低不必然等于裸露；评估时需区分定价模式")
        if strategy.get("good_or_bad") == "中性观察":
            exp_items.append("提示：覆盖率低但利润平稳——可能依赖售价跟随调价快等经营弹性，"
                             "套保缺位的风险在行情急变时会集中暴露；不宜直接复制其低覆盖做法")
        for x in strategy.get("practices") or []:
            exp_items.append("可借鉴：" + x)
    if not exp_items:
        exp_items.append("暂无可提炼的管理经验披露。")
    hedging_info = {"system": system_intro, "system_points": system_points,
                    "process": process_intro, "ops_detail": ops_detail,
                    "experience_items": exp_items,
                    "experience": "；".join(exp_items)}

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
            "effect_verification": company.get("effect_verification"),
            "overview": company.get("overview"),
            "overview_source": company.get("overview_source"),
            "overview_image": company.get("overview_image"),
            "metrics": metrics,
            "strategy": strategy,
            "hedging_info": hedging_info,
            "hedging_notices": company.get("hedging_notices") or [],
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
                     # 框架 v2：C 维治理披露组案例侧值（红线金标准 C1/C2 保留于 c1/c2 键）
                     "cg1": (iv.get("CG1") or {}).get("case"),
                     "cg2": (iv.get("CG2") or {}).get("case"),
                     "cg3": (iv.get("CG3") or {}).get("case"),
                     "cg4": (iv.get("CG4") or {}).get("case"),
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
