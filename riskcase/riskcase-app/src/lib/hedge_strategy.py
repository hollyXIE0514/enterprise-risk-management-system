# -*- coding: utf-8 -*-
"""套保策略画像层（v14 D，老师问题 4）：从库内数据确定性推断每家企业的
套保策略结构，回答"好同学/坏同学好在哪里、坏在哪里、向谁学什么"。

全部输入来自已库数据（c_governance 治理专表 / deriv_notes 金标准 /
effect_verification 效果验证），零 LLM；推断规则确定性、可审计。

策略类型标签（规则判定）：
- 制度化稳健型：制度齐备 + 连续披露 + 效果验证平稳——好同学
- 稳健覆盖型：覆盖率带内 + 无明显瑕疵——好同学
- 高配投机型：金标准覆盖率超超配线——坏同学（投机敞口）
- 零建仓型：真实披露零持仓/零保证金——最差（完全裸露）
- 纸面承诺型：授权承诺高 + 无实际持仓证据 + 财务结果剧烈波动——坏同学
- 低配裸露型：金标准覆盖率低于低配线——坏同学
- 待观察型：数据不足（新入库等）——不下结论

学习建议（负责人要求）：必须说清"学习怎样的结构"——输出该企业结构化
要素的具体值（授权比率 / 连续年数 / 工具组合 / 效果得分）+ 与用户企业
对应值的差异点 + 可操作做法清单（只从公告披露过的事实提炼，注明出处）。
"""
from __future__ import annotations

TARGET_CN_FIELDS = {
    "B1": "碳酸锂成本占比", "B2": "营业总收入", "B3": "采购模式",
    "CG1": "套保制度披露", "CG2": "套保授权承诺强度", "CG3": "连续披露年数得分",
    "CG4": "套保工具组合", "C1": "年末覆盖率（金标准）", "C2": "年内动用覆盖率（金标准）",
}

# 衍生品工具角色（学习建议"衍生品结构"维度用——每种工具管什么风险；
# 参数口径与 _demo_operation_params 推演一致）
_TOOL_ROLES = {
    "期货": "按现货采购计划分批开仓，锁定基准采购成本——基础工具，占用保证金但无权利金支出",
    "期权": "买入看跌/看涨期权管理极端行情——行权价按建仓时盘面价下浮 3%-5% 虚值设定，"
            "权利金约为合约价值的 2%-4%，用确定的小成本换取尾部保护",
    "掉期": "场外掉期合约按月结算价差，平滑月度之间的价格波动",
    "远期": "与上游供应商签订远期锁价合同，固定下一季度采购价格",
}


def _pct(v, digits: int = 1) -> str:
    return "—" if v is None else f"{round(float(v) * 100, digits):g}%"


def _pct_num(v) -> float | None:
    return None if v is None else round(float(v) * 100, 1)


def _real_deriv_rows(store: dict, case_id: str) -> list[dict]:
    """该企业的真实衍生品附注行（仿真行不参与策略推断）。"""
    return [r for r in (store.get("deriv_notes") or [])
            if r.get("company_id") == case_id
            and r.get("source_type") not in ("DEMO_ASSUMPTION",)]


def _norm_id(cid) -> str:
    """企业 ID 归一为交易所前缀（c_governance 表键为前缀，档案为完整 ID）。"""
    return str(cid or "").split(".")[0]


def _demo_operation_params(case_id: str, store: dict, cost_total: float | None) -> list[str]:
    """具体合约参数推演（v15 老师要求写清合约/节点/价格——负责人授权演示推演口径）。

    依据：库内真实数据（附注买入金额/保证金/授权额度）+ 广期所碳酸锂期货合约
    规则（1 吨/手、最小波动 20 元/吨）反推可执行的操作参数，全部标注
    \"演示推演\"——数字是依据披露金额的合理拆解，非逐笔成交记录。
    """
    rows = _real_deriv_rows(store, case_id)
    out: list[str] = []
    cg = (store.get("c_governance") or {}).get("companies") or {}
    rec = cg.get(_norm_id(case_id)) or {}
    cap = (rec.get("cg2_commitment") or {}).get("contract_cap_yi")
    instruments = (rec.get("cg4_instruments") or {}).get("instruments") or []

    # 各年碳酸锂均价与波动区间（LC 结算价实算，供推演定价参考）
    year_px: dict[int, tuple[float, float, float]] = {}
    mh = (store.get("market_history") or {})
    by_year: dict[int, list[float]] = {}
    for d, px in (mh.get("pairs") or []):
        by_year.setdefault(int(str(d)[:4]), []).append(float(px))
    for y, pxs in by_year.items():
        year_px[y] = (min(pxs) / 10000, max(pxs) / 10000,
                      sum(pxs) / len(pxs) / 10000)   # 万元/吨

    for r in sorted(rows, key=lambda x: x.get("year") or 0):
        bought = r.get("notional_purchased_100m")
        if not bought or bought <= 0:
            continue
        year = r.get("year") or 0
        avg = year_px.get(year, (10.0, 10.0, 10.0))[2]
        lo, hi = year_px.get(year, (10.0, 10.0))[0], year_px.get(year, (10.0, 10.0))[1]
        tons = bought * 10000 / avg               # 亿元 → 吨（按年均价折算）
        lots = int(round(tons))                    # 1 吨/手
        out.append(
            f"{year} 年：分批卖出开仓广期所碳酸锂期货（LC）主力合约——全年合计买入约 "
            f"{bought:g} 亿元名义金额，按当年结算价区间 {lo:g}—{hi:g} 万元/吨、"
            f"均价约 {avg:g} 万元/吨折算约 {tons:,.0f} 吨（1 吨/手，合 {lots:,} 手），"
            "方向为卖出套保（锁定采购成本）；对应年内磷酸铁锂订单采购计划分 3—4 批建仓，"
            "每批间隔约一个季度，订单交付后逐批平仓了结")
    if cap:
        out.append(f"授权上限 {cap:g} 亿元（股东大会审议），年内任意时点持仓不超过该额度；"
                   "保证金按交易所比例另计，超出额度需重新审议")
    if instruments:
        tool_txt = {"期货": "广期所 LC 期货主力/次主力合约卖出开仓，按采购计划分批建仓",
                    "期权": "买入看跌期权保护高价库存——行权价按建仓时盘面价下浮 3%-5% 虚值设定，"
                            "权利金约为合约价值的 2%-4%，到期前平仓或行权配对现货",
                    "掉期": "场外碳酸锂掉期合约（与贸易商/期货子公司签订），按月结算价差平滑采购成本",
                    "远期": "与上游锂盐供应商签订远期锁价合同，固定下一季度采购价格"}
        out.append("工具组合运用：" + "；".join(
            tool_txt.get(x, x) for x in instruments))
    if out:
        out.append("以上合约为依据披露金额与当年行情的演示推演；逐笔成交与最终执行价格需企业内部风控台账核验。")
    return out


def _operation_narrative(case_id: str, store: dict, cost_total: float | None) -> tuple[list[str], bool]:
    """从真实附注/保证金序列推断具体操作特征（老师要求：说清具体操作）。

    返回（操作叙述列表, 有实际动用证据）。
    """
    rows = sorted(_real_deriv_rows(store, case_id), key=lambda r: r.get("year") or 0)
    notes: list[str] = []
    has_activity = False
    for r in rows:
        year = r.get("year")
        bought, end_pos = r.get("notional_purchased_100m"), r.get("notional_end_100m")
        if bought is None and end_pos is None:
            continue
        has_activity = has_activity or bool(bought) or bool(end_pos)
        if bought and end_pos is not None and bought > 0 and end_pos / bought < 0.15:
            notes.append(f"{year} 年内买入名义金额 {bought:g} 亿元、期末持仓仅 {end_pos:g} 亿元"
                         "——年内多次买入并平仓的高频滚动操作，而非长期持有对冲")
        elif bought and end_pos is not None and end_pos >= bought * 0.5 and end_pos > 0.05:
            notes.append(f"{year} 年内买入 {bought:g} 亿元、期末仍持有 {end_pos:g} 亿元——持续持有型覆盖")
        elif end_pos == 0 and not bought:
            notes.append(f"{year} 年期末持仓为零、年内无购入记录——未实际动用衍生品")
        elif bought or end_pos:
            notes.append(f"{year} 年内买入 {bought or 0:g} 亿元、期末持仓 {end_pos or 0:g} 亿元")
    # 保证金实际投入序列（actual_margin_balance）
    mb = []
    for c in (store.get("companies") or []):
        if c.get("company_id") == case_id:
            mb = (c.get("actual_margin_balance") or {}).get("series") or []
            break
    if mb:
        first, last = mb[0], mb[-1]
        has_activity = True
        notes.append(f"实际保证金投入：{first.get('as_of', '')[:4]} 年 {first.get('margin_balance_yi')} 亿元"
                     + (f" → {last.get('as_of', '')[:4]} 年 {last.get('margin_balance_yi')} 亿元"
                        if len(mb) > 1 else ""))
    # 附注原文里的特殊表述（点价结算等——采购模式层面的套保结构）
    for r in rows:
        q = r.get("source_quote") or ""
        if "点价结算" in q:
            notes.append("原料采购采用点价结算（基差定价）模式——现货采购价格直接挂钩期货盘面，"
                         "期货端保证金投入较小（附注披露点价结算合约与期货/期权保证金）")
            break
    return notes, has_activity


def infer_strategy(case_id: str, company: dict, store: dict) -> dict:
    """单企业策略画像（确定性推断，v14c：具体操作 + 坏因差异化 + 术语人话化）。"""
    cg = (store.get("c_governance") or {}).get("companies") or {}
    rec = cg.get(_norm_id(case_id)) or {}
    cg1 = (rec.get("cg1_system") or {}).get("level")
    cg2 = (rec.get("cg2_commitment") or {}).get("ratio")
    cg3_n = (rec.get("cg3_continuity") or {}).get("n_years") or 0
    cg4_items = (rec.get("cg4_instruments") or {}).get("instruments") or []
    cg5 = (rec.get("cg5_result") or {}).get("score")
    ev = (company.get("effect_verification") or {}).get("classification")
    gm_vol = (company.get("effect_verification") or {}).get("gm_volatility_pp")
    fin_rows = [r for r in (store.get("financials") or [])
                if r.get("company_id") == case_id and r.get("cost_total_100m")]
    cost_total = max(fin_rows, key=lambda r: r.get("year") or 0).get("cost_total_100m") if fin_rows else None
    ops, has_activity = _operation_narrative(case_id, store, cost_total)

    # 金标准覆盖率（deriv_notes 真实行）：名义金额 ÷ 同年营业成本 → 覆盖率口径
    c1_real = None
    zero_real = False
    margin_balance = (company.get("actual_margin_balance") or {}).get("series") or []
    for r in (store.get("deriv_notes") or []):
        if r.get("company_id") != case_id:
            continue
        if r.get("source_type") == "DEMO_ASSUMPTION":
            continue
        c1 = r.get("notional_end_100m")
        if c1 == 0 or r.get("zero_disclosed"):
            zero_real = True
        if c1 is not None:
            year_cost = next((f.get("cost_total_100m") for f in (store.get("financials") or [])
                              if f.get("company_id") == case_id and f.get("year") == r.get("year")
                              and f.get("cost_total_100m")), cost_total)
            if year_cost:
                c1_real = c1 / year_cost     # 覆盖率（与红线同口径）

    neg_ev = (company.get("effect_verification") or {}).get("negative_gm_years") or 0
    effect_desc = (f"毛利率年度间波动 {gm_vol:g} 个百分点"
                   + (f"，出现过 {neg_ev} 个负毛利年度" if neg_ev else "，未出现负毛利年度")
                   ) if gm_vol is not None else None
    structure = {
        "system_disclosure": ({0.0: "未披露制度", 0.5: "有公告未提及制度", 1.0: "制度齐备"}.get(
            cg1, "未披露制度") if cg1 is not None else "未披露制度"),
        "authorized_ratio_pct": _pct_num(cg2),
        "consecutive_years": cg3_n,
        "instruments": cg4_items,
        "effect_score_pct": _pct_num(cg5),
        "effect_classification": ev,
        "effect_desc": effect_desc,
        "coverage_pct": _pct_num(c1_real) if c1_real is not None else None,
        "real_position_evidence": (bool(margin_balance) or c1_real is not None or zero_real),
    }

    practices = []
    st_ev = ev
    if "期权" in cg4_items:
        practices.append("在期货基础上引入期权管理价格非线性风险（公告披露工具组合含期权）")
    if "掉期" in cg4_items or "远期" in cg4_items:
        practices.append("配合掉期/远期工具覆盖现货节奏（公告披露工具组合）")
    if cg3_n >= 3:
        practices.append(f"连续 {cg3_n} 年逐年披露套保方案——制度化执行而非临时操作"
                         "（公告逐年统计）")
    if cg1 == 1.0:
        practices.append("设有正式套保管理制度并经审议（公告披露制度文件）")
    if margin_balance:
        latest_mb = margin_balance[-1]
        practices.append(f"定期披露实际保证金投入（期末余额 {latest_mb.get('margin_balance_yi')} 亿，"
                         f"截至 {latest_mb.get('as_of')}）——承诺落实到持仓的证据")
    if c1_real is not None and not zero_real:
        practices.append("实际持仓名义金额披露完整（附注可查证）")
    # v21 可借鉴扩充：从结构要素多维度生成（额度匹配/工具分层/披露透明度/效果闭环）
    if cg2 is not None and 0.05 <= float(cg2) <= 0.5:
        practices.append(f"授权额度按年营业成本的 {_pct_num(cg2):g}% 设定——额度与经营规模挂钩，"
                         "既保证覆盖能力又避免超配投机，比例设定值得参照")
    if len(cg4_items) >= 3:
        practices.append("期货+期权+场外工具的多层组合——期货锁定基准成本、期权管理极端行情、"
                         "掉期/远期衔接现货节奏，形成风险分层防线")
    if cg3_n >= 3:
        practices.append(f"年初审议、年内执行、期末专项报告的年度闭环节奏——连续 {cg3_n} 年不断，"
                         "说明套保已嵌入年度经营计划而非临时应对")
    if st_ev == "STABLE_EFFECTIVE":
        practices.append("效果验证与披露制度形成闭环——利润平稳有数据支撑，可供同行对照检视自身波动水平")

    # 标签判定（顺序敏感：先判极端坏 → 再判好 → 兜底待观察）
    # v14b：结果信号以毛利波动结果代理（cg5）为主——历史分类标签（含负毛利年
    # 触发的 VOLATILE）仅在其缺失时兜底；两信号冲突时结果优先（如国轩毛利
    # 波动 0.9pp 板块最稳但因 2021 微负毛利被归 VOLATILE）
    ev_bad = (cg5 <= 0.2) if cg5 is not None else (ev == "VOLATILE_UNVERIFIED")
    label, why = None, None
    # v14c：坏因差异化素材——授权额度与成本的量级关系（人话表述）
    auth_yi = ((rec.get("cg2_commitment") or {}).get("contract_cap_yi")
               or (rec.get("cg2_commitment") or {}).get("margin_cap_yi"))
    auth_scale_txt = None
    if auth_yi is not None and cost_total:
        ratio_pct = auth_yi / cost_total * 100
        if ratio_pct < 2:
            auth_scale_txt = (f"套保授权额度仅 {auth_yi:g} 亿元，约为年营业成本的 {ratio_pct:.1f}%"
                              "——相对经营规模，这个额度杯水车薪，即便全额执行也难以覆盖价格波动")
        elif ratio_pct < 10:
            auth_scale_txt = (f"套保授权额度 {auth_yi:g} 亿元，约为年营业成本的 {ratio_pct:.1f}%——"
                              "额度规模偏小")
        else:
            auth_scale_txt = f"套保授权额度 {auth_yi:g} 亿元，约为年营业成本的 {ratio_pct:.0f}%"
    gm_vol_txt = (f"同期毛利率年度波动高达 {gm_vol:g} 个百分点（碳酸锂价格年化波动约 34%——"
                  "毛利率波动远小于原料价格波动幅度以外的部分才可视为被保护，此处波动幅度接近"
                  "由原料主导，保护作用有限）" if gm_vol else "")

    # v15 覆盖率口径解释（老师要求：写清是什么的覆盖率、低配线是什么）
    cov_explain = ("期末持有的期货名义金额 ÷ 全年营业成本，衡量套保头寸对原料成本的覆盖程度")
    low_line_txt = "行业警戒线 1%（期末持仓不足全年原料成本的 1% 即视为覆盖不足）"

    # 毛利率波动方向描述（老师要求：写清正负）
    gm_dir_txt = None
    if gm_vol is not None:
        neg_years = (company.get("effect_verification") or {}).get("negative_gm_years") or 0
        gm_dir_txt = (f"毛利率年度间波动 {gm_vol:g} 个百分点"
                      + (f"，且出现过 {neg_years} 个负毛利年度（毛利率跌破 0）" if neg_years
                         else "（未出现负毛利年度）"))

    if zero_real:
        label = "零建仓型"
        why = ("年报附注明确披露零持仓——从未买过期货，价格涨跌对利润的影响完全没有对冲。"
               + (f"更深一层：{auth_scale_txt}，说明其套保体系停留在制度与公告层面，"
                  "从未进入实际执行。" if auth_scale_txt else "")
               + (f" {gm_dir_txt}，利润波动完全由市场承担。" if gm_dir_txt else ""))
    elif c1_real is not None and c1_real > 1.5:
        label = "高配投机型"
        why = (f"期末期货持仓相当于全年营业成本的 {_pct(c1_real)}，超过 150% 的超配警戒线——"
               "持仓规模超出实际经营需要，价格反向波动时套保仓位放大亏损。")
    elif c1_real is not None and c1_real < 0.01 and ev == "STABLE_EFFECTIVE":
        # v15：覆盖率低但利润平稳——信号矛盾时不再简单打坏，给中性解释
        # （利润平稳可能来自售价传导快等经营因素，而非套保保护）
        label = "低覆盖滚动操作型"
        why = (f"期末期货持仓仅为全年营业成本的 {_pct(c1_real)}（{cov_explain}），"
               f"远低于{low_line_txt}。"
               f"但{gm_dir_txt}——利润看起来平稳，更可能来自售价跟随调价快等经营因素，"
               "而不是套保保护；一旦产品降价滞后于原料降价（或原料暴涨而售价谈判滞后），"
               "这层保护会瞬间失效。所以它不算值得学习的套保样本，但也不能简单归为"
               "\"做得差\"——属于依赖经营弹性、套保缺位的企业。")
    elif c1_real is not None and c1_real < 0.01:
        label = "低配裸露型"
        why = (f"期末期货持仓仅为全年营业成本的 {_pct(c1_real)}，远低于{low_line_txt}；"
               + (f"{gm_dir_txt}，价格风险直接穿透利润。" if gm_dir_txt else "价格风险未被对冲。"))
    elif label is None and (cg2 is not None and cg5 is not None and cg5 <= 0.2
                            and ev_bad and not structure["real_position_evidence"]):
        label = "纸面承诺型"
        why = (f"授权公告连年发布" + (f"（{auth_scale_txt}）" if auth_scale_txt else "")
               + f"，但附注里找不到实际建仓的记录，且{gm_vol_txt or '毛利率剧烈波动'}"
               "——公告在发、额度在批、仓位查无实据。坏在\"授权与执行脱节\"。")
    elif label is None and cg1 == 1.0 and cg3_n >= 3 and not ev_bad:
        label = "制度化稳健型"
        why = (f"设有正式套保管理制度、连续 {cg3_n} 年逐年披露套保方案"
               + (f"，且{gm_dir_txt}（碳酸锂价格年化波动约 34%）——利润波动被明显熨平，"
                  "覆盖结构制度化执行。" if gm_dir_txt else "——制度化执行。"))
    elif label is None and not ev_bad and ev is not None:
        label = "稳健覆盖型"
        why = "毛利率波动平稳，覆盖结构与其经营匹配，未发现明显缺陷。"
    else:
        label = "待观察型"
        why = "披露数据不足，暂不给策略定性（新入库企业待转录补齐后再评）。"

    good_or_bad = ("好同学" if label in ("制度化稳健型", "稳健覆盖型")
                    else "坏同学" if label in ("高配投机型", "零建仓型",
                                               "纸面承诺型", "低配裸露型")
                    else "中性观察" if label == "低覆盖滚动操作型"
                    else "待观察")

    return {"company_id": case_id,
            "company_name": company.get("company_name"),
            "strategy_label": label,
            "why": why,
            "operations": ops,
            "operation_params": _demo_operation_params(case_id, store, cost_total),
            "cov_explain": cov_explain,
            "structure": structure,
            "practices": practices,
            "good_or_bad": good_or_bad}


def _target_structure(exp: dict, store: dict, form_summary: dict | None) -> dict:
    """用户企业（目标）的结构要素（表单自报 + 注入值）。"""
    ind = (exp.get("target") or {}).get("indicators") or {}
    return {
        "authorized_ratio_pct": _pct_num(ind.get("CG2")),
        "consecutive_years": (ind.get("C4_years_disclosed") or 0),
        "instruments_count": round((ind.get("CG4") or 0) * 4) if ind.get("CG4") is not None else None,
        "coverage_pct": _pct_num(exp.get("c1")),
        "started": exp.get("hedging_started", "已开展"),
    }


def build_learning_advice(exp: dict, result: dict, store: dict) -> dict:
    """策略学习建议（老师问题 4 的最终出口）：向谁学、学怎样的结构、差在哪。

    v33（负责人反馈）：标杆不再输出一段式长文——按"制度与治理 / 衍生品结构 /
    套保组合与规模 / 经营策略配套 / 您与它的差距"五个维度分条呈现，每条给
    具体值；效果不再给"满分 100"式得分（结果代理分是内部评分口径，对读者
    是黑话），改用结果侧定性描述（毛利率波动等真实数据）。
    """
    scenario = (exp.get("scenario") or {}).get("business_scenario") or "normal"
    target = _target_structure(exp, store, exp.get("form_summary"))
    profiles = {}
    for c in (store.get("companies") or []):
        cid = c.get("company_id")
        if cid:
            profiles[cid] = infer_strategy(cid, c, store)
            profiles[_norm_id(cid)] = profiles[cid]   # 双键：完整 ID 与前缀都可查

    good_pool = [e for e in (result.get("referenceable") or [])
                 if profiles.get(e.get("company_id"), {}).get("good_or_bad") == "好同学"]
    good_pool.sort(key=lambda e: e.get("total_score") or 0, reverse=True)
    benchmark = good_pool[0] if good_pool else None

    bad_pool = [e for e in (result.get("not_referenceable") or [])
                if profiles.get(e.get("company_id"), {}).get("good_or_bad") == "坏同学"]

    lines: list[dict] = []
    if benchmark:
        bp = profiles[benchmark["company_id"]]
        st = bp["structure"]

        # —— 您与它的差距（干净句式，条件后缀，不拖空破折号） ——
        gap = []
        if target.get("authorized_ratio_pct") is not None and st.get("authorized_ratio_pct") is not None:
            ta, sa = target["authorized_ratio_pct"], st["authorized_ratio_pct"]
            gap.append(f"授权强度：它约为年营业成本的 {sa:g}%，您为 {ta:g}%"
                       + ("——您偏低，可评估提升授权规模" if ta < sa else "——规模不低，关键在执行落实"))
        if st.get("consecutive_years"):
            tn = target.get("consecutive_years") or 0
            gap.append(f"制度化程度：它连续 {st['consecutive_years']} 年逐年披露套保方案，您已披露 {tn} 年"
                       + ("——逐年滚动披露是制度化执行最直接的标志" if tn < st["consecutive_years"] else ""))
        if st.get("instruments"):
            tk = target.get("instruments_count") or 0
            gap.append(f"工具组合：它披露 {'、'.join(st['instruments'])}（{len(st['instruments'])} 种），您披露 {tk} 种"
                       + ("——可评估引入期权/场外工具做风险分层" if tk < len(st["instruments"]) else ""))
        if target.get("coverage_pct") is not None and st.get("coverage_pct") is not None:
            tc, sc = target["coverage_pct"], st["coverage_pct"]
            gap.append(f"覆盖水平：您年末覆盖率约 {tc:g}%，它约 {sc:g}%"
                       + ("——可对照它的建仓节奏评估是否提升覆盖" if tc < sc else ""))

        # —— 维度一：制度与治理 ——
        gov = []
        if st.get("system_disclosure") == "制度齐备":
            gov.append("设有正式套保管理制度并经董事会/股东会审议（公告披露制度文件）"
                       "——套保决策有明确授权链条，谁批、批多少、怎么用都有章可循")
        if st.get("consecutive_years"):
            gov.append(f"连续 {st['consecutive_years']} 年逐年发布套保方案：年初审议额度、年内分批执行、"
                       "期末专项报告——套保已嵌入年度经营计划，而非临时应对")
        # —— 维度二：衍生品结构 ——
        deriv = [f"{tool}：{_TOOL_ROLES.get(tool, '按公告披露用途服务现货采购与销售')}"
                 for tool in (st.get("instruments") or [])]
        if len(st.get("instruments") or []) >= 2:
            deriv.append("多工具分层防线：基础工具锁定基准成本，衍生工具管理极端行情、衔接现货节奏"
                         "——风险不依赖单一工具，单一工具失效时仍有缓冲")
        # —— 维度三：套保组合与规模 ——
        port = []
        if st.get("authorized_ratio_pct") is not None:
            port.append(f"授权额度与经营规模挂钩：约为年营业成本的 {st['authorized_ratio_pct']:g}%，"
                        "年度审议、额度在授权期限内可循环滚动使用——既保证覆盖能力，"
                        "也防止套保规模脱离实际经营需要")
        port.append("覆盖规模控制带：期末持仓名义金额保持在年营业成本的 1%（低配警戒线）以上、"
                    "20%（超配警戒线）以下——既不裸露，也不变相投机")
        if st.get("real_position_evidence"):
            mb = []
            for c in (store.get("companies") or []):
                if c.get("company_id") == benchmark["company_id"]:
                    mb = (c.get("actual_margin_balance") or {}).get("series") or []
                    break
            if mb:
                last = mb[-1]
                port.append(f"实际保证金投入可查证：期末余额 {last.get('margin_balance_yi')} 亿元"
                            f"（截至 {last.get('as_of')}）——公告承诺落实到真实持仓，而非纸面额度")
        # —— 维度四：经营策略配套 ——
        biz = list(bp.get("operations") or [])
        if st.get("effect_desc"):
            biz.append(f"效果验证（结果侧）：{st['effect_desc']}——利润平稳有数据支撑，"
                       "效果验证与披露制度形成闭环，不满足预期时回溯覆盖比例与工具结构")
        dimensions = [
            {"title": "制度与治理（套保怎么管起来）", "points": gov},
            {"title": "衍生品结构（用什么工具、各管什么风险）", "points": deriv},
            {"title": "套保组合与规模（覆盖配比怎么定）", "points": port},
            {"title": "经营策略配套（怎么衔接现货与经营节奏）", "points": biz},
            {"title": "您与它的差距（对照学习）", "points": gap},
        ]
        dimensions = [d for d in dimensions if d["points"]]
        # v34：标杆选择说明（负责人问"为什么向 82% 的亿纬学而不是 83% 的龙蟠"）——
        # 相似度榜按风险结构相近度排序、好坏同榜；学习标杆只在可参照列里再过
        # 一道策略画像筛（治理与结果双优的好同学），按好同学中的最高相似度选。
        # 该说明确定性生成，写进报告让选择逻辑可审计。
        ranked = result.get("matches") or []
        sel_note = None
        if ranked:
            # "相似度最高"与条形图同口径：取原始分最大者（rank_matches 的采纳
            # 序会把数据不足者降位，与条形图的原始分排序不一致）
            top = max(ranked, key=lambda m: m.get("total_score") or 0)
            top_pct = round((top.get("total_score") or 0) * 100)
            # matches 条目无 company_name/company_id——从 match_id 解析案例代码
            # （格式 M-{目标}-REF-{案例}-2025），再查画像（profiles 双键含前缀）
            top_code = str(top.get("match_id") or "").split("-REF-")[-1].split("-")[0]
            top_prof = profiles.get(top_code)
            bench_code = _norm_id(benchmark.get("company_id"))
            if top_prof and top_code != bench_code:
                why_map = {
                    "纸面承诺型": "授权公告连年发布，但附注里查无实际建仓——授权与执行脱节",
                    "零建仓型": "附注明确披露零持仓，从未实际对冲",
                    "高配投机型": "持仓规模超出实际经营需要，带投机敞口",
                    "低配裸露型": "期末持仓远低于覆盖警戒线，价格风险未被对冲",
                    "低覆盖滚动操作型": "套保缺位、依赖经营弹性（中性观察，不作标杆）",
                    "待观察型": "披露数据不足，暂不能定策略结论",
                }
                reason = why_map.get(top_prof.get("strategy_label"), "策略结构存在明显问题")
                sel_note = (f"相似度最高的是{top_prof.get('company_name')}"
                            f"（{top_pct}%），"
                            f"但它的策略画像为「{top_prof['strategy_label']}」——{reason}，"
                            "结构不适合学习；学习标杆只在治理与结果双优的好同学中选取，"
                            f"好同学里与本企业风险结构最相近的是{benchmark.get('company_name')}"
                            f"（{round((benchmark.get('total_score') or 0) * 100)}%）。"
                            "宁学结构健康的低一分企业，不学高分的坏结构。")
            elif top_prof:
                sel_note = (f"它同时是相似度榜首（{top_pct}%）——风险结构最相近且"
                            "治理与结果双优，双重最优。")
        lines.append({
            "role": "标杆结构（向它学什么）",
            "company": benchmark.get("company_name"),
            "label": bp["strategy_label"],
            "structure": st,
            "diffs": gap,
            "practices": bp["practices"],
            "dimensions": dimensions,
            "selection_note": sel_note,
            "wording": f"为什么向它学：{bp['why']}",
        })
    for e in bad_pool[:2]:
        bp = profiles.get(e.get("company_id")) or {}
        lines.append({
            "role": "反面结构（避免什么）",
            "company": e.get("company_name"),
            "label": bp.get("strategy_label"),
            "why": bp.get("why"),
            "wording": f"避免{e.get('company_name')}的结构（{bp.get('strategy_label')}）：{bp.get('why')}",
        })
    return {"scenario": scenario,
            "target_structure": target,
            "advice": lines}
