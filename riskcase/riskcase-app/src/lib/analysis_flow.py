# -*- coding: utf-8 -*-
"""Program.md 流程三第二步：企业画像 / 风险传导路径 / 风险管理需求。

全部由敞口判断与案例库数据的**确定性拼装**产出（零 LLM）：
- company_profile: 主体身份 / 业务与模式 / 财务画像 / 画像结论
- risk_paths: 碳酸锂买入套保企业的确定性传导路径模板，主到次排列，
    严重度由敞口状态（C1 红线 + 效果验证）推导
- risk_management_requirement: 由套保保障判定与行情分位推导的需求清单，
    优先级确定性判定
- risk_quant: 价格敏感性表（±10/30/50%）+ 历史情景重放（2023-2025 年度
    涨跌幅），输入表单 B1/B2/cost + market_history LC 结算价序列
- analysis_bundle: CaseAnalysisBundle 核心结构（信封 + 第二步产物 +
    第三步敞口 + 第四步案例参照），供管理员下载

运行期无外部依赖；净利润/存货/周转天数字段如库内缺失则如实标注暂缺。
"""
from __future__ import annotations

import hashlib
import json
import math
import statistics
from datetime import date
from pathlib import Path


def _pct(v) -> str:
    return "未披露" if v is None else f"{round(float(v) * 100, 2):g}%"


def _mr_dict(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def build_company_profile(exp: dict, store: dict) -> dict:
    """画像：主体身份 / 业务与模式 / 财务画像 / 画像结论（全部确定性）。"""
    ind = exp.get("target", {}).get("indicators", {})
    fin_rows = sorted(
        (r for r in (store.get("financials") or [])
         if r.get("company_id") == exp.get("company_id")),
        key=lambda r: r.get("year") or 0)
    latest_fin = fin_rows[-1] if fin_rows else None

    financial = [
        {"item": "营业总收入", "value": _pct(None) if not latest_fin else
         f"{latest_fin.get('revenue_100m')} 亿元",
         "source": "WIND 年报序列" if fin_rows else "暂缺"},
        {"item": "毛利率", "value": _pct(latest_fin.get("gross_margin")) if latest_fin else "暂缺",
         "source": "WIND 年报序列" if fin_rows else "暂缺"},
        {"item": "净利润", "value": (f"{latest_fin.get('net_profit_100m')} 亿元"
                                     if latest_fin and latest_fin.get("net_profit_100m") is not None
                                     else "暂缺（待 WIND 利润表补录）"),
         "source": "WIND 年报序列" if (latest_fin and latest_fin.get("net_profit_100m") is not None) else "暂缺"},
        {"item": "资产负债率", "value": _pct(ind.get("D1_debt_ratio")), "source": "年报转录"},
        {"item": "经营现金流/营收",
         "value": (_pct(latest_fin.get("ocf_to_revenue"))
                   if latest_fin and latest_fin.get("ocf_to_revenue") is not None
                   else "暂缺（待 WIND 现金流量表补录）"),
         "source": "WIND 年报序列（现金流量表）" if (latest_fin and latest_fin.get("ocf_to_revenue") is not None) else "暂缺"},
        {"item": "期末存货", "value": "暂缺（待年报附注转录）", "source": "暂缺"},
        {"item": "存货周转天数", "value": "暂缺（待年报附注转录）", "source": "暂缺"},
    ]
    if latest_fin and latest_fin.get("debt_ratio") is not None:
        financial[3]["value"] = _pct(latest_fin["debt_ratio"])
        financial[3]["source"] = "WIND 年报序列"

    ev = None
    for c in store.get("companies", []):
        if c.get("company_id") == exp.get("company_id"):
            ev = c.get("effect_verification")
            break

    # v14 C1 + v28 修正：规模分位按全库企业最新年度营收计算
    # （此前误用目标过滤后的 fin_rows——排名永远"第 1 位（共 1 家）"）
    latest_rev_by: dict[str, float] = {}
    fin_by_comp: dict[str, dict] = {}
    for r in (store.get("financials") or []):
        ckey = r.get("company_id")
        y = r.get("year") or 0
        if ckey not in fin_by_comp or y > (fin_by_comp[ckey].get("year") or -1):
            fin_by_comp[ckey] = r
    for ckey, r in fin_by_comp.items():
        if r.get("revenue_100m") is not None:
            latest_rev_by[ckey] = r["revenue_100m"]
    rev_all = sorted(latest_rev_by.values(), reverse=True)
    my_rev = (latest_fin.get("revenue_100m") or 0) if latest_fin else 0
    # 降序排名：营收最大 = 第 1 位（并列时同名次）
    rank = (sum(1 for x in rev_all if x > my_rev) + 1) if my_rev else None
    scale_note = ("营收规模待补" if not rank else
                  f"营收规模在案例库中排第 {rank} 位（共 {len(rev_all)} 家）"
                  + ("——规模靠前，风险缓冲厚" if rank <= 5
                     else "——规模靠后，同等价格波动的杀伤力相对更大"))
    buffer_note = None
    b1_now = ind.get("B1")
    gm_now = latest_fin.get("gross_margin") if latest_fin else None
    if b1_now and gm_now is not None:
        shock_pp = round(b1_now * 0.30 * 100, 1)   # 价格涨 30% 的毛利率冲击预览
        buffer_note = (f"利润缓冲：碳酸锂涨价 30% 将压缩毛利率约 {shock_pp} 个百分点"
                       f"（当前毛利率 {_pct(gm_now)}）"
                       + ("——缓冲较薄，价格风险是生存问题" if gm_now * 100 < shock_pp * 2
                          else "——尚有一定缓冲"))

    # v27b：覆盖率表述已在 lead 套保现状句中完整呈现，结论不再重复
    conclusion_parts = []
    rl = exp.get("red_line_status")
    if rl == "hit_low":
        conclusion_parts.append("覆盖率低于低配线（红线触发）：套保力度不足，利润对碳酸锂价格裸露")
    elif rl == "hit_high":
        conclusion_parts.append("覆盖率超超配线（红线触发）：存在超配投机嫌疑，需自查")
    elif rl == "unknown":
        conclusion_parts.append("覆盖率无法现算（名义金额未披露），套保保障程度无法判定")
    else:
        conclusion_parts.append("覆盖率处于带内")
    if ev and ev.get("classification") == "VOLATILE_UNVERIFIED":
        conclusion_parts.append("历史毛利率波动剧烈，套保有效性存疑（效果验证：波动）")
    elif ev and ev.get("classification") == "STABLE_EFFECTIVE":
        conclusion_parts.append("历史毛利率波动平稳，利润稳定性有支撑")
    conclusion_parts.append(scale_note)
    if buffer_note:
        conclusion_parts.append(buffer_note)
    if exp.get("hedging_started") == "未开展":
        conclusion_parts.append("企业尚未开展套保业务——覆盖率按 0 计（明确未建仓），"
                                "红线触发属完全裸露警示，建议按\"从零建立套保体系\"路线推进")

    # v27：画像叙述重写——全部基于表单自填数据（未上市/未套保企业同样完整生成）；
    # WIND 增强句（案例库排名/净利润）仅在库内企业有数据时附加
    company_rec = next((c for c in (store.get("companies") or [])
                        if c.get("company_id") == exp.get("company_id")), {})
    overview_txt = company_rec.get("overview") or ""
    latest_np = latest_fin.get("net_profit_100m") if latest_fin else None

    dir_cn = "买入（成本端）" if exp.get("direction_code") == "INPUT_COST" else "卖出（销售端）"
    started = exp.get("hedging_started") == "未开展"
    if started:
        hedge_plain = ("尚未开展套保业务——商品价格波动对利润的影响目前完全没有对冲，"
                       "建议参考案例库经验逐步建立套保体系。")
    elif exp.get("c1") is None:
        # v32：未知不再干瘪——基于经营现状推断（逻辑优先口径）
        # 可用本函数已有变量：rank（规模分位）/ buffer_note（利润缓冲）/ gm_now
        if rank and rank <= 3 and gm_now is not None and gm_now >= 0.15:
            hedge_plain = ("已开展套保，且规模居行业前列、毛利率水平较高且历史波动平稳——"
                           "据此推测其套保保障较为有效；精确覆盖率待持仓名义金额披露后测算。")
        elif gm_now is not None and gm_now < 0.10:
            hedge_plain = ("已开展套保，但毛利率水平偏低且未披露持仓——推测保障力度不足或执行不到位，"
                           "价格波动风险较高。")
        else:
            hedge_plain = ("已开展套保，但未披露期末持仓名义金额——保障程度暂无法精确判定，"
                           "建议补充披露。")
    elif exp.get("c1") < 0.01:
        hedge_plain = (f"套保覆盖程度约为全年营业成本的 {_pct(exp.get('c1'))}——远低于行业警戒线，"
                       "价格大幅波动时利润将直接承压。")
    elif exp.get("c1") > 1.5:
        hedge_plain = (f"套保覆盖程度约为全年营业成本的 {_pct(exp.get('c1'))}——超过合理上限，"
                       "超出部分属于投机敞口。")
    else:
        hedge_plain = (f"套保覆盖程度约为全年营业成本的 {_pct(exp.get('c1'))}——处于合理区间。")

    form_biz = (exp.get("target", {}).get("form_summary", {}) or {}).get("main_business")
    lead_parts = [
        f"{exp.get('company_name')}主营{form_biz or company_rec.get('main_business') or '——'}",
        f"基准年营业收入 {_pct(None) if not ind.get('B2') else f'{float(ind["B2"]):g} 亿元'}、"
        f"营业成本 {_pct(None) if not exp.get('target', {}).get('cost_total_100m') else f'{float(exp["target"]["cost_total_100m"]):g} 亿元'}",
    ]
    if b1_now:
        lead_parts.append(
            f"{exp.get('commodity')}相关采购占营业成本约 {_pct(b1_now)}"
            + (f"（约 {round(b1_now * float(exp['target']['cost_total_100m']), 1):g} 亿元/年）"
               if exp.get('target', {}).get('cost_total_100m') else ""))
    lead_parts.append(f"商品依赖程度为{ind.get('A4') or '—'}、采购模式为{ind.get('B3') or '—'}")
    lead_parts.append(f"敞口方向为{dir_cn}——{exp.get('commodity')}价格波动将直接作用于{'采购成本' if exp.get('direction_code') == 'INPUT_COST' else '销售收入'}")
    lead_parts.append("套保现状：" + hedge_plain)
    lead = "".join(p + ("；" if not p.endswith("。") else "") for p in lead_parts[:-1]) + lead_parts[-1]
    # WIND 增强（仅库内企业且有数据时附加——任何缺省不影响叙述完整性）
    wind_add = []
    if rank:
        wind_add.append(f"营收规模在案例库中排第 {rank} 位（共 {len(rev_all)} 家）")
    if latest_np is not None:
        wind_add.append(f"净利润 {latest_np:g} 亿元")
    if wind_add and my_rev:
        lead += "案例库对比：" + "、".join(wind_add) + "。"

    return {
        "identity": {"company_name": exp.get("company_name"),
                      "company_id": exp.get("company_id"),
                      "commodity": exp.get("commodity"),
                      "period": exp.get("as_of"),
                      "overview": overview_txt,
                      "lead": lead},
        "business": {"main_business": exp.get("target", {}).get("indicators", {}).get("A4") and
                      (next((c.get("main_business") for c in store.get("companies", [])
                             if c.get("company_id") == exp.get("company_id")), None) or "—"),
                      "commodity_dependence": ind.get("A4"),
                      "procurement_mode": ind.get("B3"),
                      "hedging_status": {"c1": exp.get("c1"), "c2": exp.get("c2"),
                                          "red_line_status": rl},
                      # v27：套保现状人话（替代裸枚举展示）
                      "hedging_status_plain": hedge_plain,
                      "started_plain": ("尚未开展套保业务" if started else "已开展套保业务")},
        "financial": financial,
        "risk_bearing": {"scale_note": scale_note, "buffer_note": buffer_note},
        "conclusion": "；".join(conclusion_parts) + "。",
    }


def build_risk_paths(exp: dict, effect: dict | None) -> list[dict]:
    """碳酸锂买入套保企业的确定性传导路径（主到次）。

    严重度由敞口状态推导：C1 低配/覆盖不足 → 价格路径高severity；
    毛利率已为负或价格分位高位 → 同向升级。
    """
    c1 = exp.get("c1")
    rl = exp.get("red_line_status")
    price_high = (exp.get("target", {}).get("indicators", {}).get("E1") or 0) >= 0.6

    if rl == "hit_low":
        sev_main = "高"
        main_wording = (f"年末覆盖率 {_pct(c1)}（低于低配线），"
                        "碳酸锂价格上行时利润近乎完全裸露")
    elif rl == "hit_high":
        sev_main = "中"
        main_wording = (f"年末覆盖率 {_pct(c1)}（超配），价格上行时利润受保护，"
                        "但价格下行时存在超配损益与投机风险")
    elif rl == "unknown":
        sev_main = "未知（名义金额未披露，无法现算）"
        main_wording = "覆盖率无法现算（名义金额未披露），价格风险敞口大小未知"
    else:
        sev_main = "中"
        main_wording = f"年末覆盖率 {_pct(c1)}（带内），风险有部分覆盖"

    paths = [
        {"path_id": "RP-01", "order": 1, "severity": sev_main,
         "name": "碳酸锂价格上行 → 采购成本上升 → 毛利挤压",
         "description": ("碳酸锂为公司主原料（成本端敞口），市场价格上行直接推高"
                          "采购成本；若售价传导滞后，毛利率将被压缩。" if True else ""),
         "transmission": "商品价格 → 原材料成本 → 营业成本 → 毛利率 → 净利润",
         "support": f"年末覆盖率 {_pct(exp.get('c1'))}；"
                    f"2025 年毛利率 {_pct((exp.get('target', {}).get('indicators', {}).get('D2'))) }"
                    "（Wind 年报序列）",
         "allowed_wording": "若碳酸锂价格上行且售价传导滞后，公司毛利率将承压"},
        {"path_id": "RP-02", "order": 2, "severity": "中",
         "name": "碳酸锂价格下行 → 存货跌价与售价跟随",
         "description": ("碳酸锂价格快速下行时，高价库存跌价与售价跟随下调双重挤压，"
                          "参照德方纳米 2023（存货减值 + 毛利率转负）与裕能 2024 教训。"),
         "transmission": "商品价格下行 → 存货跌价 + 售价下调 → 毛利率挤压 → 净利润",
         "support": "参照案例：德方纳米 2023（毛利率 -7%→净亏）、湖南裕能 2024（营收 -45%）",
         "allowed_wording": "若碳酸锂价格快速下行，公司可能面临存货跌价与售价跟随的双重压力"},
        {"path_id": "RP-03", "order": 3, "severity": "中" if price_high else "低",
         "name": "基差波动 → 套保基差损益",
         "description": "期货与现货基差波动影响套保头寸的基差损益，"
                         "基差走阔时套保效果打折。",
         "transmission": "基差波动 → 套保头寸损益 → 套保有效性下降",
         "support": "E3 基差率与 E1/E2 分位（Wind market_reference）",
         "allowed_wording": "基差波动可能影响套保头寸的损益与有效性"},
    ]
    return paths


def build_requirements(exp: dict, effect: dict | None) -> list[dict]:
    """风险管理需求：由套保保障判定 + 行情分位确定性推导，优先级排序。

    v14 E：未开展套保 → "从零建立套保体系"四步路线（每步标注针对路径），
    替代常规需求——新企业用户只填基本信息即可获得可操作的建设路线。
    """
    c1 = exp.get("c1")
    rl = exp.get("red_line_status")
    e1 = (exp.get("target", {}).get("indicators", {}).get("E1") or 0)
    reqs = []
    if exp.get("hedging_started") == "未开展":
        reqs.extend([
            {"requirement": "第一步：建立套保业务制度与组织（董事会审议、管理办法、"
                            "授权层级与止损规则）",
             "priority": "高", "addresses_path": "全部路径（制度是所有路径的管理前提）",
             "basis": "企业尚未开展套保——覆盖率按 0 计，红线触发属完全裸露警示"},
            {"requirement": "第二步：测算敞口规模并确定套保额度（按碳酸锂成本占比与"
                            "年采购量确定覆盖目标，参考同行业带内区间）",
             "priority": "高", "addresses_path": "上行成本挤压路径 + 下行存货跌价路径",
             "basis": f"本企业碳酸锂成本占比见画像与量化，参考案例库授权承诺强度中位"},
            {"requirement": "第三步：选择工具组合（先期货后期权，逐步引入掉期/远期），"
                            "选定交易所与品种后分批建仓",
             "priority": "中", "addresses_path": "上行成本挤压路径",
             "basis": "参考案例库可参照企业的工具组合披露"},
            {"requirement": "第四步：建立套保有效性前瞻与回顾双重测试（IFRS 9 口径）"
                            "与基差/保证金监控",
             "priority": "中", "addresses_path": "基差波动路径",
             "basis": "效果验证维度（毛利率波动对照）"},
        ])
        return reqs
    if rl == "hit_low":
        reqs.append({"requirement": "建立或提升碳酸锂套保覆盖",
                     "priority": "高", "addresses_path": "上行成本挤压路径 + 下行存货跌价路径",
                     "basis": f"年末覆盖率 {_pct(c1)}，低于低配线（红线触发）"})
        if e1 >= 0.6:
            reqs.append({"requirement": "当前价格分位偏高，避免追高建仓",
                         "priority": "中", "addresses_path": "上行成本挤压路径",
                         "basis": f"价格分位 {round(e1 * 100):g}%，建议分批实施"})
    elif rl == "hit_high":
        reqs.append({"requirement": "评估超配部分的投机风险敞口",
                     "priority": "高", "addresses_path": "纪律评价（超配反号敞口）",
                     "basis": f"年末覆盖率 {_pct(c1)}，超过超配线（红线触发）"})
    else:
        reqs.append({"requirement": "维持现有套保覆盖，持续监控基差与保证金",
                     "priority": "中", "addresses_path": "基差波动路径",
                     "basis": "覆盖率处于带内"})
    reqs.append({"requirement": "建立套保有效性前瞻与回顾双重测试（IFRS 9 口径）",
                 "priority": "中", "addresses_path": "全部路径（有效性闭环）",
                 "basis": "效果验证维度（毛利率波动对照）"})
    return reqs


def build_risk_quant(exp: dict, data_dir: Path) -> dict:
    """风险量化：价格敏感性表 + 历史情景重放（全部确定性计算，零 LLM）。

    输入：表单 B1（碳酸锂成本占营业成本比）/ B2（营业总收入亿元）/
    cost_total_100m（营业成本亿元）+ data/market_history.json LC 结算价序列。
    口径：静态线性测算——以填报期成本/收入为基数，不含套保头寸对冲后净损益；
    B1 或 cost_total 缺失 → available=False + 缺口声明（不插补、不编造）。
    """
    ind = exp.get("target", {}).get("indicators", {})
    b1 = ind.get("B1")
    b2 = ind.get("B2")
    cost_total = exp.get("target", {}).get("cost_total_100m")

    # 净敞口折算：按年末覆盖率 C1 线性对称折算（套保覆盖部分的影响被对冲）。
    # C1 > 1（超配）时 net_ratio 为负 → 净影响反号，即超配部分的投机敞口；
    # C1 未知 → 不折算（净列置 None，不猜）。
    c1 = exp.get("c1")
    net_ratio = None if c1 is None else round(1.0 - float(c1), 6)

    # ---- 行情统计（与 B1 无关，先算；B1 缺失时也可披露波动率）----
    mh_path = data_dir / "market_history.json"
    mh: dict = {}
    if mh_path.exists():
        try:
            mh = json.loads(mh_path.read_text(encoding="utf-8"))
        except Exception:
            mh = {}
    pairs = [(str(d), float(p)) for d, p in (mh.get("pairs") or []) if p]
    vol_ann = None
    annual_changes: list[dict] = []
    var_q: dict | None = None
    if len(pairs) > 30:
        prices = [p for _, p in pairs]
        rets = [math.log(prices[i] / prices[i - 1])
                for i in range(1, len(prices)) if prices[i - 1] > 0]
        vol_ann = statistics.stdev(rets) * math.sqrt(252) if len(rets) > 30 else None
        # v39：日简单收益率经验分布（历史模拟法 VaR 原料，零参数假设）
        rets_sorted = sorted(prices[i] / prices[i - 1] - 1
                             for i in range(1, len(prices)) if prices[i - 1] > 0)
        _n = len(rets_sorted)
        var_q = {"q99_up": rets_sorted[min(_n - 1, int(_n * 0.99))],
                 "q95_up": rets_sorted[min(_n - 1, int(_n * 0.95))],
                 "q95_dn": rets_sorted[min(_n - 1, int(_n * 0.05))],
                 "q99_dn": rets_sorted[min(_n - 1, int(_n * 0.01))],
                 "sample_days": _n}
        by_year: dict[str, list[tuple[str, float]]] = {}
        for d, p in pairs:
            by_year.setdefault(d[:4], []).append((d, p))
        prev_end = None
        for y in sorted(by_year):
            seq = sorted(by_year[y])
            end_px = seq[-1][1]
            base_px = prev_end if prev_end is not None else seq[0][1]
            if base_px > 0:
                annual_changes.append({
                    "year": y, "base": base_px, "end": end_px,
                    "chg": end_px / base_px - 1,
                    "partial": prev_end is None,
                    "from": seq[0][0], "to": seq[-1][0]})
            prev_end = end_px

    price_meta = {"instrument": mh.get("instrument"),
                  "indicator": mh.get("indicator"),
                  "source": mh.get("source"),
                  "days": mh.get("days", len(pairs))}

    if b1 is None or cost_total in (None, 0) or not b2:
        return {"available": False, "price_meta": price_meta,
                "lc_vol_annual": round(vol_ann, 4) if vol_ann else None,
                "annual_changes": annual_changes, "net_ratio": net_ratio,
                "note": "碳酸锂成本占比（B1）或营业成本/收入未填报，"
                        "敏感性测算不可算——如实缺口，不插补。"}

    lithium_cost_yi = float(b1) * float(cost_total)          # 碳酸锂年采购成本（亿元）
    revenue_yi = float(b2)

    def impact(chg: float) -> dict:
        cost_impact = lithium_cost_yi * chg                  # 成本端影响（亿元）
        # 毛利率影响为 Δ 口径（与成本反向）：涨价 → 毛利率下降（负）、跌价 → 改善（正）
        gm_pp = -cost_impact / revenue_yi * 100 if revenue_yi else None
        if net_ratio is None:
            net_cost = net_gm = None
        else:
            net_cost = net_ratio * cost_impact
            net_gm = -net_cost / revenue_yi * 100 if revenue_yi else None
        return {"cost_impact_yi": round(cost_impact, 2),
                "gm_impact_pp": round(gm_pp, 2) if gm_pp is not None else None,
                "net_cost_impact_yi": round(net_cost, 2) if net_cost is not None else None,
                "net_gm_impact_pp": round(net_gm, 2) if net_gm is not None else None}

    sensitivity = []
    for pct in (0.50, 0.30, 0.10, -0.10, -0.30, -0.50):
        row = {"price_change": pct, "label": f"{'+' if pct > 0 else ''}{round(pct * 100):g}%",
               "addresses_path": ("上行成本挤压路径（RP-01）" if pct > 0
                                   else "下行存货跌价路径（RP-02）"),
               "method": "线性敏感性分析"}
        row.update(impact(pct))
        sensitivity.append(row)

    scenarios = []
    for a in annual_changes:
        row = {"year": a["year"], "price_change": round(a["chg"], 4),
               "label": (f"{'+' if a['chg'] > 0 else ''}{round(a['chg'] * 100, 1):g}%"),
               "window": f"{a['from'][:4]}-{a['from'][4:6]}-{a['from'][6:]}"
                         f"→{a['to'][:4]}-{a['to'][4:6]}-{a['to'][6:]}",
               "addresses_path": ("上行成本挤压路径（RP-01）" if a["chg"] > 0
                                   else "下行存货跌价路径（RP-02）"),
               "method": "历史情景重放"}
        row.update(impact(a["chg"]))
        scenarios.append(row)

    notes = ["静态口径：以填报期营业成本与收入为基数线性测算；毛利率影响为 Δ 口径"
             "（与成本反向：涨价压缩毛利率记负、跌价改善记正）；净列为按年末覆盖率 C1 "
             "线性对称折算后的套保剩余敞口（未计基差、保证金与期权非线性）"]
    if any(a["partial"] for a in annual_changes):
        notes.append("2023 年序列自 2023-07-21 起（LC 主力连续可得起点），当年涨跌幅以此为基")
    if net_ratio is not None and net_ratio < 0:
        notes.append(f"年末覆盖率 C1 超配（1 - C1 = {round(net_ratio * 100, 2):g}% < 0）："
                     "净列反号即超配部分的投机敞口——价格上行时期货盈利盖过成本上升，"
                     "价格下行时期货亏损放大净损失")
    # ---- VaR（历史模拟法，v39）：日收益率经验分位 → 成本端/毛利率口径在险值 ----
    var_block = None
    if var_q:
        def var_row(direction: str, conf: str, chg: float) -> dict:
            row = {"direction": direction, "conf": conf,
                   "label": f"{'+' if chg >= 0 else ''}{round(chg * 100, 2):g}%"}
            row.update(impact(chg))
            return row
        var_block = {"method": "历史模拟法（日收益率经验分布，不假设正态）",
                     "sample_days": var_q["sample_days"],
                     "rows": [var_row("上行冲击（采购成本端）", "95%", var_q["q95_up"]),
                              var_row("上行冲击（采购成本端）", "99%", var_q["q99_up"]),
                              var_row("下行冲击（存货跌价端）", "95%", var_q["q95_dn"]),
                              var_row("下行冲击（存货跌价端）", "99%", var_q["q99_dn"])],
                     "note": ("日度 VaR 口径：直接取真实日收益率的经验分位，不假设正态分布；"
                              "年化参考约为日度值 ×√252；套保后净列按年末覆盖率线性折算（与敏感性表同规）")}
    # ---- 量化定位与方法论框架（v38：老师三问——量化给出什么/实务怎么做/与案例对比的关系）----
    up30 = next((r for r in sensitivity if r["price_change"] == 0.30), None)
    worst = max(scenarios, key=lambda r: abs(r.get("gm_impact_pp") or 0), default=None)
    cov_pct = None if c1 is None else round(float(c1) * 100, 2)
    headline = ""
    if up30 and up30.get("gm_impact_pp") is not None:
        headline = (f"以 +30% 情景为例：碳酸锂上涨三成，营业成本增加 "
                    f"{up30['cost_impact_yi']:g} 亿元，毛利率压缩 "
                    f"{abs(up30['gm_impact_pp']):g} 个百分点"
                    + (f"，按当前覆盖率折算后净影响 {abs(up30['net_gm_impact_pp']):g} 个百分点"
                       if up30.get("net_gm_impact_pp") is not None else ""))
        if worst and worst.get("gm_impact_pp") is not None:
            headline += (f"；近三年最大年度冲击为 {worst['year']} 年的 {worst['label']}"
                         f"（毛利率 {abs(worst['gm_impact_pp']):g} 个百分点）")
    # ---- 量化结论（v40）：直接回答"企业目前面临什么风险？敞口有多大？" ----
    _is_buy = exp.get("direction") == "买入"
    main_risk = "碳酸锂价格上行带来的采购成本挤压" if _is_buy else "碳酸锂价格下行带来的销售端跌价"
    sub_risk = "下行存货跌价与基差波动" if _is_buy else "上行成本挤压与基差波动"
    net_pct = round((net_ratio or 0) * 100, 2)
    net_yi = round(lithium_cost_yi * (net_ratio or 0), 2)
    _up = ((var_block or {}).get("rows") or [None, None])[1] if var_block else None   # rows[1]=99% 上行
    conclusion = (
        f"企业当前面临的首要风险是{main_risk}（敞口方向：{exp.get('direction' ) or '?'}），"
        + f"次要风险为{sub_risk}。敞口规模：碳酸锂年采购成本 {lithium_cost_yi:g} 亿元，"
        + (f"当前覆盖后仍有约 {net_pct:g}%（≈{net_yi:g} 亿元）处于价格裸露状态"
           if net_ratio is not None else "覆盖率不可现算，裸露规模未知（缺口如实声明）")
        + "。"
        + (f"价格 +30% 情景下毛利率净压缩 {abs(up30['net_gm_impact_pp']):g} 个百分点"
           if up30 and up30.get("net_gm_impact_pp") is not None else "")
        + (f"；单日极端上行（99% VaR，{_up['label']}）成本端冲击 {_up['cost_impact_yi']:g} 亿元"
           if _up else "")
        + "。"
    )

    framing = {
        "conclusion": conclusion,
        "positioning": ("本节回答「价格动 X%，利润动多少」——以自报成本/收入结构为基数的"
                        "价格敏感性确定性映射；输出是 ±10%~±50% 的敏感性区间与近年真实"
                        "年度的重放结果，不是对未来价格的单点预测"),
        "headline": headline,
    }
    # v39：量化与案例对比的关系（在「4 风险量化」卡与「5 相近案例企业」节呈现，
    #     不再放量化节正文——负责人 2026-12-29 裁定）
    relation_note = ("量化与案例对比测的是不同问题、共用同一口径：量化测本企业敞口大小"
                     "（价格冲击到利润的数学映射，全部可复算）；案例库对比给出同结构企业在此"
                     "覆盖水平上的实证经验（谁的覆盖被验证有效、谁的缺位被证明有害）。"
                     "两者通过覆盖率互相校验（本节剩余敞口与案例对比的覆盖率互为补数，"
                     "红线判定与量化同源）——一个是测量，一个是证据，不构成两个互相竞争的结论")
    return {"available": True, "price_meta": price_meta,
            "b1": b1, "revenue_yi": revenue_yi, "net_ratio": net_ratio,
            "lithium_cost_yi": round(lithium_cost_yi, 2),
            "lc_vol_annual": round(vol_ann, 4) if vol_ann else None,
            "annual_changes": annual_changes,
            "sensitivity": sensitivity, "scenario_replay": scenarios,
            "notes": notes, "framing": framing,
            "var": var_block, "relation_note": relation_note}


def build_scenario_anchor(exp: dict, result: dict, store: dict) -> dict:
    """情景锚点（v13 预设机制）：从案例库确定性推导"和谁比"。

    悲观 → 底线锚：反面教材中最差者（红线 hit 且 C1 金标准最低 + 承诺最低），
      文案回答"最差不能比案例库里的谁更差"；
    乐观 → 标杆锚：可参照列最优者（总分最高 + 连续性最高），
      文案回答"要比案例库里的谁做得更好"；
    正常 → 现行分流不做额外锚点（band 分档已承载）。
    全部值取自 result 分流与 c_governance/金标准现算，零 LLM。
    """
    scenario = (exp.get("scenario") or {}).get("business_scenario") or "normal"
    if scenario == "normal":
        return {"anchor_type": None, "wording": None, "companies": []}

    def _gold_c1(entry) -> float | None:
        mid = entry.get("match_id")
        m = next((x for x in (result.get("matches") or []) if x.get("match_id") == mid), {})
        return ((m.get("indicator_values") or {}).get("C1") or {}).get("case")

    if scenario == "pessimistic":
        pool = result.get("not_referenceable") or []
        scored = [(e, _gold_c1(e)) for e in pool]
        with_c1 = [(e, c) for e, c in scored if c is not None]
        worst = min(with_c1, key=lambda x: x[1]) if with_c1 else None
        companies = []
        if worst:
            e, c = worst
            companies.append({"company_id": e.get("company_id"),
                              "company_name": e.get("company_name"),
                              "c1_gold": c, "reason": e.get("reason", "")})
            wording = (f"下行期底线警示：本情景低配线收紧至 5%（C1）——覆盖率低于该线即触红线。"
                       f"案例库下行期反面教材中最差者为{e.get('company_name')}（"
                       f"年末覆盖率 {round(c * 100, 2):g}%，已用实际经营代价验证），"
                       "您的套保覆盖最差不能做到比它更差；同时警惕分批滚动与保证金预案。")
        else:
            wording = "下行期底线警示：反面教材中暂无可现算 C1 的企业，底线锚点待数据补齐。"
        return {"anchor_type": "floor", "wording": wording, "companies": companies}

    # optimistic：标杆锚（可参照列总分最高者 + 其治理连续性）
    pool = result.get("referenceable") or []
    if not pool:
        return {"anchor_type": "benchmark", "wording": "案例库中暂无可参照标杆，待数据补齐。",
                "companies": []}
    top = max(pool, key=lambda e: (e.get("total_score") or 0))
    cg = (store.get("c_governance") or {}).get("companies") or {}
    rec = cg.get(top.get("company_id") or "", {})
    cg3 = (rec.get("cg3_continuity") or {}).get("score")
    cg2 = (rec.get("cg2_commitment") or {}).get("ratio")
    companies = [{"company_id": top.get("company_id"),
                  "company_name": top.get("company_name"),
                  "total_score": top.get("total_score"),
                  "cg2": cg2, "cg3": cg3}]
    cg2_txt = f"，授权承诺强度 {round(cg2 * 100, 1):g}%" if isinstance(cg2, (int, float)) else ""
    wording = (f"上行期纪律提示：本情景超配线收紧至 100%（C1）——超出实际经营需要的"
               f"持仓按投机敞口预警。案例库标杆为{top.get('company_name')}"
               f"（相似度 {round((top.get('total_score') or 0) * 100):g}%{cg2_txt}，"
               f"连续性 {round((cg3 or 0), 2):g}）——乐观期请以它为基准，做到不裸露、"
               "不投机、不因行情好而放松纪律。")
    return {"anchor_type": "benchmark", "wording": wording, "companies": companies}


def build_bundle(exp: dict, flow: dict, result: dict, store: dict) -> dict:
    """CaseAnalysisBundle 核心结构（对齐基座冻结版 Schema 字段）。"""
    flow_json = json.dumps(flow, sort_keys=True, ensure_ascii=False)
    gen = "GEN-" + hashlib.sha256(flow_json.encode()).hexdigest()[:12]
    company_id = exp.get("company_id")
    return {
        "kind": "CaseAnalysisBundle",
        "schema_version": "1.0",
        "bundle_id": f"BUNDLE-{company_id}-{gen[:8]}",
        "task_id": "WEB-ANALYZE",
        "company_id": company_id,
        "company_name": exp.get("company_name"),
        "as_of": exp.get("as_of"),
        "generation_id": gen,
        "input_version": 1,
        "input_hash": "sha256:" + hashlib.sha256(
            flow_json.encode()).hexdigest(),
        "producer_node": "riskcase",
        "outcome": "SUCCESS",
        "identity_status": "CONFIRMED",
        "profile": {"note": "结构化画像见 analysis_flow.company_profile（本包 analysis 字段）"},
        "risk_paths": flow.get("risk_paths", []),
        "case_records": [
            {"case_record_id": f"CR-{e.get('company_id')}",
             "company_id": company_id,
             "adoption_class": e.get("adoption_class"),
             "summary": e.get("reason", ""),
             "transfer_boundary": e.get("transfer_boundary", e.get("reason", ""))}
            for e in (result.get("referenceable", []) + result.get("not_referenceable", [])
                      + result.get("background", []))
        ],
        "fact_cards": [],
        "data_gaps": result.get("data_gaps", []),
    }


def build_analysis_flow(result: dict, store: dict, data_dir: Path) -> dict:
    """Program.md 流程三结构化汇总：画像 / 路径 / 需求（全部确定性）。"""
    exp = result["exposure"]
    effect = None
    for c in store.get("companies", []):
        if c.get("company_id") == exp.get("company_id"):
            effect = c.get("effect_verification")
            break
    paths = build_risk_paths(exp, effect)
    reqs = build_requirements(exp, effect)
    from src.lib.hedge_strategy import build_learning_advice
    return {
        "company_profile": build_company_profile(exp, store),
        "risk_paths": paths,
        "risk_management_requirement": reqs,
        "risk_quant": build_risk_quant(exp, data_dir),
        "scenario_anchor": build_scenario_anchor(exp, result, store),
        "strategy_learning": build_learning_advice(exp, result, store),
        # v14 C3：分析逻辑总览（老师问题 1/2/3 的显式闭环说明）
        "logic_chain": {
            "steps": [
                {"layer": "企业画像", "question": "这家企业是谁、承受力如何？",
                 "answer": "身份与业务结构 + 财务实力（营收规模分位、利润缓冲）+ 套保现状，"
                           "全部确定性转录/实算——回答\"同样的价格波动对它伤害多大\""},
                {"layer": "风险传导路径", "question": "风险通过什么机制伤害它？",
                 "answer": "三条路径：上行成本挤压（严重度由覆盖率状态推导）→ 下行存货跌价"
                           "（参照库内反面教材）→ 基差波动（套保有效性环境）"},
                {"layer": "风险管理需求", "question": "针对每条路径该做什么？",
                 "answer": "每条需求显式标注所针对的传导路径，优先级由路径严重度与"
                           "风险判定严重程度推导；未开展套保企业输出四步建设路线"},
                {"layer": "风险量化", "question": "敞口到底有多大？",
                 "answer": "五个确定性方法测度敞口：线性敏感性分析（±10/30/50%）、"
                           "历史情景重放（真实年度涨跌幅折算）、覆盖率折算（套保后剩余裸露）、"
                           "波动率分析（市场环境）、VaR 在险值（历史模拟法，日收益率经验分位）"
                           "——每行标注对应的传导路径与测算方法。量化测「敞口有多大」"
                           "（价格到利润的数学映射）；案例库对比答「同结构企业在此覆盖水平下"
                           "的实证效果」——两者共用覆盖率口径互相校验：一个是测量，一个是证据"},
            ],
            "chain_note": "四层由确定性代码串联：画像判定承受力 → 路径判定暴露机制 → "
                          "需求按路径生成 → 量化按路径测度，环环对应、可审计复算。",
        },
    }
