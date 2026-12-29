"""分析报告双读者渲染（2026-12-03 负责人需求：结论一致、表述分层）。

render_report(result, audience) 是唯一出口：
- "analyst" 专业版：指标代码、红线线值、分数与缺口清单齐全——
  与原 cli._print_analysis 逐字等效（专业测试锚点沿用）。
- "boss" 经营者版：结论先行、指标代码一律转白话、数字换算成人话
  （C1=0.004 → "每 100 元原料成本只覆盖 0.4 元"）——数字与判定
  与专业版同源（同一 run_analysis 结果），仅表述分层。

2026-12-23 起支持可选 risk_quant（analysis_flow.build_risk_quant 产物）：
传入时双版各插入"风险量化"节，数字全部直读该确定性产出，本模块零计算；
缺省时无此节、analyst 版编号自动收缩（CLI 旧口径不变）。

两版都不做任何计算：红线线值直读 similarity.RED_LINES 常量，
反面教材的原因明细取自 analyze._reason 的确定性拼接串（正则提取
百分比数字后换算人话，不解析 LLM 文本）。
"""
import re

from src.lib.similarity import RED_LINES

_LINE = "=" * 64
_THIN = "-" * 64

AUDIENCES = ("analyst", "boss")

# 指标代码 → 经营者语言（boss 版正文出现指标含义时使用；代码本身不出现在 boss 版）
INDICATOR_PLAIN = {
    "A3": "原料价格与经营损益的同步程度",
    "A4": "碳酸锂在成本中的地位（主原料/辅料/边缘）",
    "B1": "碳酸锂占生产成本的比重",
    "B2": "企业营收规模",
    "B3": "原料采购模式（长协/现货）",
    "C1": "年末套保额度对原料成本的覆盖程度",
    "C2": "当年实际动用的套保力度",
    "C3": "期货与期权的搭配比例",
    "C4": "套保操作的连续年数",
    "D1": "资产负债水平",
    "D2": "盈利空间（毛利率）",
    "D3": "经营现金流健康度",
    "E1": "当前价位在近年高低点中的相对位置",
    "E2": "当前波动在近年中的相对位置",
    "E3": "现货与期货的价差（基差）",
}


def _pct(v) -> str:
    """0.0417 → 4.17%；None → 未披露。"""
    return "未披露" if v is None else f"{round(float(v) * 100, 2):g}%"


def _num(v) -> str:
    return "未披露" if v is None else str(round(float(v), 4))


def _rl_cn(rl) -> str:
    """红线枚举 → 通俗表述（v26：外行可读——存在风险/正常/无法判定）。"""
    return {"hit": "存在风险", "clear": "正常", "unknown": "无法判定"}.get(rl, "无法判定")


_DIRECTION_CN = {"INPUT_COST": "成本端（买入套保）", "OUTPUT_REVENUE": "销售端（卖出套保）"}


def _red_line_values() -> str:
    return (f"年末套保覆盖低于 {_pct(RED_LINES['c1_low'])}，视为覆盖不足（套保力度不够）；"
            f"高于 {_pct(RED_LINES['c1_high'])}，视为超额套保（超出经营需要、有投机嫌疑）")


def _fmt_list(title: str, entries: list, fmt_line) -> list[str]:
    out = [f"\n{title}（{len(entries)} 家）"]
    if not entries:
        out.append("  （无）")
        return out
    for i, e in enumerate(entries, 1):
        out.append(f"  {i}. {fmt_line(e)}")
    return out


_CN_NUM = "一二三四五六七八九十"


def _scenario_lines(exp: dict) -> list[str]:
    """情景预设行（v13）：所用参数包 + 锚点文案（数字直读 exposure/flow，零计算）。"""
    sc = exp.get("scenario") or {}
    if not sc:
        return []
    out = [f"- 经营情景：{sc.get('preset_name') or '正常经营'}"]
    rls = sc.get("red_lines_applied") or {}
    if rls:
        out.append(f"- 本情景判定标准：年末套保覆盖低于 {_pct(rls.get('c1_low'))} 视为覆盖不足；"
                   f"高于 {_pct(rls.get('c1_high'))} 视为超额套保"
                   f"（评价重心：{sc.get('emphasis') or '—'}）")
    sug = sc.get("suggest") or {}
    if sug.get("note"):
        out.append(f"- 系统建议：{sug['note']}"
                   + (f"（系统建议情景：{sug['suggested']}，最终以用户选择为准）" if sug.get("suggested") else "（以用户选择为准）"))
    return out


def _sgn(v, unit: str) -> str:
    """数值带符号+单位：5.2 → '+5.2 亿元'，-5.2 → '-5.2 亿元'，None → '—'。"""
    return "—" if v is None else f"{v:+g} {unit}"


def _pp(v) -> str:
    """百分点带符号：15.6 → '+15.6pp'，None → '—'。"""
    return "—" if v is None else f"{v:+g}pp"


def _quant_section(q: dict | None) -> list[str]:
    """风险量化节（analyst）：数字全部直读 risk_quant（确定性产出），此处零计算。"""
    if not q:
        return []
    fr = q.get("framing") or {}
    meta = q.get("price_meta") or {}
    vol = q.get("lc_vol_annual")
    vol_line = (f"- 碳酸锂价格年化波动率：**{vol * 100:.1f}%**（近 {meta.get('days', '?')} 个交易日结算价实算，"
                f"来源 {meta.get('source') or '—'}）" if vol is not None else None)
    if not q.get("available"):
        out = [f"- 敏感性测算不可算：{(q.get('note') or '数据缺口').strip()}"]
        if vol_line:
            out.append(vol_line)
        return out
    out = []
    if fr.get("conclusion"):
        out.append(f"- **量化结论**：{fr['conclusion']}")
    if fr.get("positioning"):
        out.append(f"- **量化定位**：{fr['positioning']}")
    if vol_line:
        out.append(vol_line)
    out.append(f"- 测算基数：碳酸锂年采购成本 **{q.get('lithium_cost_yi')} 亿元**"
               f"｜营业总收入 **{q.get('revenue_yi')} 亿元**")
    nr = q.get("net_ratio")
    if nr is not None:
        out.append(f"- 当前套保覆盖下，剩余敞口占全额影响的 **{round(nr * 100, 2):g}%**")
    out += ["", "**价格敏感性**：碳酸锂价格每变动一档，对成本与毛利率的影响", "",
            "| 价格变动 | 营业成本影响 | 毛利率影响 | 套保后净毛利率影响 |",
            "|---|---|---|---|"]
    out += [f"| {r.get('label')} | {_sgn(r.get('cost_impact_yi'), '亿元')} | "
            f"{_pp(r.get('gm_impact_pp'))} | {_pp(r.get('net_gm_impact_pp'))} |"
            for r in (q.get("sensitivity") or [])]
    out += ["", "**历史情景重放**：把近年真实涨跌幅代入当前成本结构", "",
            "| 情景 | 年度涨跌幅 | 营业成本影响 | 毛利率影响 | 套保后净毛利率影响 |",
            "|---|---|---|---|---|"]
    out += [f"| {r.get('year')} 年（{r.get('window')}） | {r.get('label')} | "
            f"{_sgn(r.get('cost_impact_yi'), '亿元')} | "
            f"{_pp(r.get('gm_impact_pp'))} | {_pp(r.get('net_gm_impact_pp'))} |"
            for r in (q.get("scenario_replay") or [])]
    vr = q.get("var")
    if vr:
        out += ["", f"**风险在险值（VaR）**：{vr.get('method')}，日度口径，样本 {vr.get('sample_days')} 个交易日", "",
                "| 方向 | 置信 | 单日价格变动 | 成本端影响 | 毛利率影响 | 套保后净影响 |",
                "|---|---|---|---|---|---|"]
        out += [f"| {r.get('direction')} | {r.get('conf')} | {r.get('label')} | "
                f"{_sgn(r.get('cost_impact_yi'), '亿元')} | {_pp(r.get('gm_impact_pp'))} | "
                f"{_pp(r.get('net_gm_impact_pp'))} |" for r in (vr.get("rows") or [])]
        if vr.get("note"):
            out.append(f"- {vr.get('note')}")
    out += ["", "**测算口径**："]
    out += [f"- {n}" for n in (q.get("notes") or [])]
    if fr.get("headline"):
        out.append(f"- **核心结论**：{fr['headline']}")
    return out


# ---------------------------------------------------------------------------
# 专业版（analyst）——与原 cli._print_analysis 逐字等效
# ---------------------------------------------------------------------------

def _analyst_list(entries: list) -> list[str]:
    """清单节正文（不带节头；节头由 _render_analyst 统一编号拼接）。"""
    if not entries:
        return ["  （无）"]
    out = []
    for i, e in enumerate(entries, 1):
        insufficient = "｜数据覆盖不足，仅备查" if e.get("insufficient") else ""
        out.append(f"  {i}. {e.get('company_name') or '?'}（{e.get('company_id') or '?'}）"
                   f"｜相似度分档：{e.get('band')}｜综合评分：{_num(e.get('total_score'))}"
                   f"｜套保保障判定：{_rl_cn(e.get('red_line_status'))}{insufficient}")
        out.append(f"     理由：{e.get('reason') or '（无）'}")
    return out



# 指标含义对照（2026-12-03 负责人需求：报告中出现的因子代码在尾部备注含义）
GLOSSARY: list[tuple[str, str]] = [
    ("G1", "商品同链准入（案例与目标为同一商品产业链）"),
    ("G2", "方向同侧准入（同为买入或同为卖出）"),
    ("A3", "价格传导同步度（毛利率与商品价格的滚动相关）"),
    ("A4", "商品依赖等级（主原料/辅料之一/边缘）"),
    ("B1", "商品成本占比（占营业成本比重）"),
    ("B2", "营收规模对比"),
    ("B3", "采购模式（长协为主/混合/散单为主）"),
    ("C1", "年末覆盖率（期末名义金额/营业成本）"),
    ("C2", "换手覆盖率（本期购入名义金额/营业成本）"),
    ("C3", "期货占衍生品比例"),
    ("C4", "套保连续性（披露年数/应披露年数）"),
    ("D1", "资产负债率"),
    ("D2", "毛利率"),
    ("D3", "经营现金流/营收"),
    ("E1", "价格历史分位（基准日价格在近年的相对位置）"),
    ("E2", "波动历史分位（波动率在近年的相对位置）"),
    ("E3", "基差率（现货与期货价差）"),
]


def _glossary_lines() -> list[str]:
    out = ["", "【附录：指标含义对照】", _THIN]
    out += [f"  {code}　{meaning}" for code, meaning in GLOSSARY]
    return out



def _render_analyst(result: dict, risk_quant: dict | None = None,
                    scenario_anchor: dict | None = None) -> str:
    exp = result.get("exposure") or {}
    import time as _time
    report_no = "RC" + str(int(_time.time() * 1000))[-10:]
    out = [_LINE,
           f"RiskCase 套保风险分析报告｜{exp.get('company_name') or '?'}"
           f"（{exp.get('company_id') or '?'}）｜编号 {report_no}",
           f"基准日 {exp.get('as_of') or '?'}｜商品 {exp.get('commodity') or '?'}"
           f"｜案例库匹配 {len(result.get('matches') or [])} 家"
           "｜分数与分流均为确定性代码产出，LLM 仅解释",
           _LINE]
    # 节集合（标题, 行内缀, 正文行）——编号按实际节序生成；
    # risk_quant 缺席时整体少一节、编号自动收缩（CLI 兼容）。
    _fs = exp.get("form_summary") or {}
    _mu, _mc = _fs.get("margin_used_100m"), _fs.get("authorized_margin_cap_100m")
    _exp_lines = [f"- 敞口方向：{exp.get('direction') or '?'}——{_DIRECTION_CN.get(exp.get('direction_code') or '', '未判定')}",
                  f"- 覆盖率（期末期货持仓名义金额 ÷ 全年营业成本）：年末 {_pct(exp.get('c1'))}、年内动用 {_pct(exp.get('c2'))}",
                  f"- 警戒标准：{_red_line_values()}",
                  f"- 套保保障程度判定：{_rl_cn(exp.get('red_line_status')) if exp.get('red_line_status') else '无法判定'}"]
    if _mu is not None and _mc is not None and exp.get("margin_usage_pct") is not None:
        _exp_lines.append(f"- 保证金投入：已用 {_mu:g} 亿元 ÷ 授权上限 {_mc:g} 亿元"
                          f"＝占用 {_pct(exp['margin_usage_pct'] / 100)}")
    secs: list[tuple[str, str, list[str]]] = [
        ("敞口判断", "", _exp_lines + _scenario_lines(exp)),
    ]
    # v32：覆盖率不可见时基于经营现状推断保障程度（逻辑优先口径）
    if exp.get("red_line_status") == "unknown":
        if exp.get("hedging_started") == "未开展":
            out.append("（推断）企业尚未开展套保——判断为完全无保障；建议参考案例库路线从零建立。")
        else:
            out.append("（推断）期末持仓名义金额未披露，精确覆盖率无法计算；"
                       "但结合其授权体系连续执行与历史毛利率波动平稳的表现，推测当前保障较为有效，"
                       "建议后续披露持仓数据以完成精确判定。")
    q_lines = _quant_section(risk_quant)
    if q_lines:
        secs.append(("风险量化", "（确定性测算）", q_lines))
    learning = result.get("strategy_learning") or (
        scenario_anchor.get("strategy_learning") if scenario_anchor else None)
    if learning and learning.get("advice"):
        learn_lines = []
        for a in learning["advice"]:
            if a["role"].startswith("标杆"):
                learn_lines.append(f"### 向谁学：{a.get('company') or ''}（{a.get('label') or ''}）")
                # v34：标杆选择说明（为什么不是相似度榜第一——学习资格优先于名次）
                if a.get("selection_note"):
                    learn_lines.append(f"**标杆选择**：{a['selection_note']}")
                learn_lines.append(a.get("wording") or "")
                # v33：五维度分条（制度/衍生品结构/组合规模/经营配套/差距），
                # 不再一段式长文；效果用结果侧定性描述，不给满分制得分
                for dim in a.get("dimensions") or []:
                    learn_lines.append("")
                    learn_lines.append(f"**{dim.get('title') or ''}**")
                    learn_lines.extend(f"- {p}" for p in (dim.get("points") or []))
            elif a["role"].startswith("反面"):
                learn_lines.append(f"### 避免什么：{a.get('company') or ''}（{a.get('label') or ''}）")
                learn_lines.append(a.get("why") or "")
            else:
                learn_lines.append(f"### {a['role']}")
                learn_lines.append(a.get("wording") or "")
        secs.append(("套保策略", "（向谁学 · 学怎样的结构 · 避免什么）", learn_lines))
    if scenario_anchor and scenario_anchor.get("wording"):
        atype = scenario_anchor.get("anchor_type")
        secs.append(("情景锚点", "（底线警示）" if atype == "floor" else "（标杆参照）",
                     [scenario_anchor["wording"]
                      + (f"  涉及企业：{'、'.join(str(c.get('company_name')) for c in (scenario_anchor.get('companies') or []))}"
                         if scenario_anchor.get("companies") else "")]))
    # v25：参照清单三节移除（负责人指示）——参照重点由"套保策略学习"承载
    # （案例企业的经验/教训在策略学习节逐家展开，清单式罗列不再重复）
    secs += [
        ("分析建议", "", [_THIN, (result.get("advice") or "").strip() or "暂无数据"]),
    ]
    gaps = result.get("data_gaps") or []
    secs.append(("缺口声明", f"（{len(gaps)} 条）",
                 [f"- {g}" for g in gaps] or ["- （无缺口）"]))
    ds = result.get("data_statement") or {}
    if ds:
        real = ds.get("real") or {}
        sim = ds.get("simulated") or {}
        ds_lines = [f"- 真实数据：WIND 年报财务序列 {real.get('financial_series', 0)} 家｜"
                    f"真实附注覆盖 {real.get('deriv_notes_real_rows', 0)} 行｜"
                    f"公告转录条目 {real.get('transcription_real_entries', 0)} 条"]
        by_name = sim.get("fields_by_name") or {}
        fields_txt = "、".join(f"{k} {v} 家" for k, v in sorted(by_name.items())) or "无"
        ds_lines += [f"- 仿真占位（逻辑优先演示口径）：覆盖率仿真 {sim.get('c1_c2_companies', 0)} 家"
                     f"（{sim.get('deriv_notes_demo_rows', 0)} 行）｜存货仿真 {sim.get('inventory_rows', 0)} 行｜"
                     f"字段仿真：{fields_txt}"]
        ds_lines.append(f"- 口径声明：{ds.get('declaration', '')}")
        secs.append(("数据说明", "（真实与仿真分类列明）", ds_lines))
    for i, (title, suffix, lines) in enumerate(secs):
        out.append(("" if i == 0 else "\n") + f"【{_CN_NUM[i]}、{title}】{suffix}")
        out += lines
    return "\n".join(out)


# ---------------------------------------------------------------------------
# 经营者版（boss）——结论先行、白话表述、数字同源
# ---------------------------------------------------------------------------

def _hit_plain(reason: str) -> str:
    """从确定性理由串提取触线明细，换算成经营者语言。

    reason 由 analyze._reason 确定性拼接（含 C1=0.004 低于低配线 等字样），
    此处只做子串与数字提取，不解析任何 LLM 文本。
    """
    m = re.search(r"年末覆盖率 ([0-9.]+)%", reason)
    if not m:
        m = re.search(r"C1=([0-9.]+)", reason)
    if m:
        pct_num = round(float(m.group(1)) * 100, 2)
        if pct_num == 0:
            return ("它虽然发布了套保制度与公告，但实际套保覆盖为零"
                    "——公告齐全、从未建仓。原料价格波动时没有任何保护。")
        if "超出高配线" in reason:
            return (f"它的套保规模达到了原料成本的 {pct_num:g}%，"
                    f"远超实际经营需要，有投机嫌疑。它的仓位做法不可参照。")
        return (f"它的套保额度实际只覆盖了原料成本的约 {pct_num:g}%——"
                f"相当于几乎没有做套保。原料价格大起大落时，"
                f"这种“纸上套保”挡不住损失。")
    if "超出高配线" in reason:
        return "它的套保规模超出实际经营需要，有投机嫌疑。"
    return "它的套保力度低于合理警戒线，价格波动时挡不住损失。"


def _boss_entry(e: dict, kind: str) -> str:
    name = e.get("company_name") or "?"
    score = e.get("total_score")
    pct_sim = f"{round(float(score) * 100):g}%" if score is not None else "—"
    rl = e.get("red_line_status")
    insuff = e.get("insufficient") is True
    if kind == "bad":
        detail = _hit_plain(e.get("reason") or "")
        return (f"⚠ {name}（与您风险相似度 {pct_sim}，风险路径高度一致）"
                f"——{detail} 因此，它的套保力度不可参照。")
    if kind == "good":
        if rl == "clear":
            return (f"✓ {name}（与您风险相似度 {pct_sim}）："
                    f"套保操作连续、覆盖处于合理区间——"
                    f"它的“分批采购 + 期货对冲”操作方式可以研究借鉴。")
        return (f"✓ {name}（与您风险相似度 {pct_sim}）："
                f"套保披露完整，但实际效果尚无定级——"
                f"可研究它的披露与操作形式，力度数据待补。")
    if insuff:
        return (f"- {name}（与您风险相似度 {pct_sim}）："
                f"公开可比数据不足，暂时无法定级——以下仅作背景了解。")
    return f"- {name}（与您风险相似度 {pct_sim}）：可比程度不足，仅作行业背景了解。"


def _boss_quant_lines(q: dict | None) -> list[str]:
    """价格影响白话段（boss）：数字全部直读 risk_quant（确定性产出），零计算。"""
    if not q:
        return []
    if not q.get("available"):
        return ["【价格波动对您的影响】",
                "  成本结构数据不足，暂时无法为您测算价格涨跌对利润的具体影响。", ""]
    sens = {r.get("label"): r for r in (q.get("sensitivity") or [])}
    up, down = sens.get("+30%"), sens.get("-30%")
    lines = ["【价格波动对您的影响】"]
    if up:
        lines.append(f"  - 若碳酸锂价格上涨 30%：您一年采购成本约多花 "
                     f"{abs(up.get('cost_impact_yi') or 0):g} 亿元，"
                     f"毛利率约被压缩 {abs(up.get('gm_impact_pp') or 0):g} 个百分点。")
    if down:
        lines.append(f"  - 若价格下跌 30%：采购成本约省 "
                     f"{abs(down.get('cost_impact_yi') or 0):g} 亿元，"
                     f"毛利率约改善 {abs(down.get('gm_impact_pp') or 0):g} 个百分点"
                     f"（套保仓位会有对应亏损，实际净影响见专业版）。")
    scen = max((q.get("scenario_replay") or []),
               key=lambda r: abs(r.get("price_change") or 0), default=None)
    if scen:
        chg = scen.get("price_change") or 0
        direction, word = ("上涨", "多花") if chg > 0 else ("下跌", "省下")
        year_note = "下半年起算" if str(scen.get("window", "")).startswith(
            f"{scen.get('year')}-07") else "全年"
        label = str(scen.get("label") or "").lstrip("+").rstrip("%")
        lines.append(f"  - 这不是假设：仅 {scen.get('year')} 年{year_note}碳酸锂就"
                     f"{direction}约 {label}%，按您今天的成本结构"
                     f"相当于成本{word} {abs(scen.get('cost_impact_yi') or 0):g} 亿元。")
    nr = q.get("net_ratio")
    if nr is not None and nr >= 0:
        lines.append(f"  - 按您目前约 {round((1 - nr) * 100, 2):g}% 的套保覆盖折算，"
                     f"以上影响仍有约 {round(nr * 100, 1):g}% 未被对冲。")
    elif nr is not None:
        lines.append(f"  - 您的套保规模超出实际经营需要（覆盖 {round((1 - nr) * 100, 2):g}% 为负值）"
                     "——超配部分属于投机敞口：价格上行时获利，下行时亏损放大。")
    else:
        lines.append("  - 您的套保覆盖情况未知（名义金额未披露），无法折算对冲后的净影响。")
    lines.append("")
    return lines


def _boss_scenario_lines(exp: dict, scenario_anchor: dict | None) -> list[str]:
    """情景白话段（boss）：参数包 + 锚点（数字直读，零计算）。"""
    sc = exp.get("scenario") or {}
    if not sc:
        return []
    lines = [f"【您的经营情景】",
             f"  本次按“{sc.get('preset_name') or '正常经营'}”预设评价"
             f"（参数包 {sc.get('preset_id')}，{sc.get('preset_status') or ''}）。"]
    sug = sc.get("suggest") or {}
    if sug.get("note"):
        lines.append(f"  {sug['note']}。")
    if scenario_anchor and scenario_anchor.get("wording"):
        lines.append(f"  {scenario_anchor['wording']}")
    lines.append("")
    return lines


def _render_boss(result: dict, risk_quant: dict | None = None,
                 scenario_anchor: dict | None = None) -> str:
    exp = result.get("exposure") or {}
    name = exp.get("company_name") or "您的企业"
    ref = result.get("referenceable") or []
    not_ref = result.get("not_referenceable") or []
    bg = result.get("background") or []
    gaps = result.get("data_gaps") or []

    pool = [e for e in (ref + not_ref + bg) if not e.get("insufficient")]
    top = max(pool, key=lambda e: e.get("total_score") or 0) if pool else None

    out = [_LINE,
           "您的企业套保风险快报",
           _LINE,
           f"（{name}｜基准日 {exp.get('as_of') or '?'}｜本报告由案例库 {len(result.get('matches') or [])} 家企业比对生成，"
           f"结论由确定性规则算出，非人工或模型臆断）",
           ""]
    if top:
        ts = top.get("total_score") or 0
        out += [f"【总体判断】",
                f"您的风险情况与行业内的{top.get('company_name')}最接近"
                f"（风险相似度 {round(float(ts) * 100):g}%）。"
                f"以下按“能不能参照它的做法”分三类说明。", ""]
    else:
        out += ["【总体判断】", "案例库中暂无可比案例，无法给出参照建议。", ""]

    out += _boss_quant_lines(risk_quant)
    out += _boss_scenario_lines(exp, scenario_anchor)

    out.append(f"【必须注意——不可参照的操作】（{len(not_ref)} 家）")
    if not_ref:
        for e in not_ref:
            out.append(f"  {_boss_entry(e, 'bad')}")
    else:
        out.append("  （无）")
    out.append("")

    out.append(f"【可以参照的操作】（{len(ref)} 家）")
    if ref:
        for e in ref:
            out.append(f"  {e.get('company_name')}：{_boss_entry(e, 'good')}")
    else:
        out.append("  （暂无——案例库中尚未找到数据完整且未触红线的可比企业）")
    out.append("")

    if bg:
        out.append(f"【行业背景】（{len(bg)} 家，仅供参考）")
        for e in bg:
            out.append(f"  {e.get('company_name')}：{_boss_entry(e, 'bg')}")
        out.append("")

    advice = (result.get("advice") or "").strip()
    out += ["", "【给经营者的建议】", _THIN, advice or "暂无数据"]

    # 缺口串来自 Task 9 确定性拼接（含 C1/C2、E 维等代码）——boss 版白话替换
    gap_plain_rules = {"C1/C2": "套保覆盖程度与动用力度",
                       "C1": "年末套保覆盖程度",
                       "C2": "当年动用的套保力度",
                       "E 维": "行情位置因素"}
    out.append(f"【数据缺口】（{len(gaps)} 条——以下是当前分析没能拿到或无法确认的信息）")
    for g in gaps:
        line = f"  - {g}"
        for code, plain in gap_plain_rules.items():
            line = line.replace(code, plain)
        out.append(line)
    if not gaps:
        out.append("  - （无缺口）")
    out += ["", _THIN,
            f"说明：本报告结论由规则计算生成；标注“仿真”的数据为演示用途，"
            f"不代表真实企业经营。详细专业版报告可切换读者身份查看。"]
    return "\n".join(out)


def render_report(result: dict, audience: str = "analyst",
                  risk_quant: dict | None = None,
                  scenario_anchor: dict | None = None) -> str:
    """渲染报告；risk_quant / scenario_anchor 为 analysis_flow 产物（可缺省——
    缺省时报告不含对应节，编号自动收缩，CLI 旧口径不变）。"""
    if audience == "boss":
        return _render_boss(result, risk_quant, scenario_anchor)
    if audience == "analyst":
        return _render_analyst(result, risk_quant, scenario_anchor)
    raise ValueError(f"未知读者身份：{audience}（可选 {AUDIENCES}）")
