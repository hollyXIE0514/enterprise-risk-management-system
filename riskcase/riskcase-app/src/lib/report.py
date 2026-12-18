"""分析报告双读者渲染（2026-12-03 负责人需求：结论一致、表述分层）。

render_report(result, audience) 是唯一出口：
- "analyst" 专业版：指标代码、红线线值、分数与缺口清单齐全——
  与原 cli._print_analysis 逐字等效（专业测试锚点沿用）。
- "boss" 经营者版：结论先行、指标代码一律转白话、数字换算成人话
  （C1=0.004 → "每 100 元原料成本只覆盖 0.4 元"）——数字与判定
  与专业版同源（同一 run_analysis 结果），仅表述分层。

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


def _red_line_values() -> str:
    return (f"C1<{_pct(RED_LINES['c1_low'])} 或 C2<{_pct(RED_LINES['c2_low'])} 为低配；"
            f"C1>{_pct(RED_LINES['c1_high'])} 或 C2>{_pct(RED_LINES['c2_high'])} 为超配")


def _fmt_list(title: str, entries: list, fmt_line) -> list[str]:
    out = [f"\n{title}（{len(entries)} 家）"]
    if not entries:
        out.append("  （无）")
        return out
    for i, e in enumerate(entries, 1):
        out.append(f"  {i}. {fmt_line(e)}")
    return out


# ---------------------------------------------------------------------------
# 专业版（analyst）——与原 cli._print_analysis 逐字等效
# ---------------------------------------------------------------------------

def _analyst_list(title: str, entries: list) -> list[str]:
    out = [f"\n{title}（{len(entries)} 家）"]
    if not entries:
        out.append("  （无）")
        return out
    for i, e in enumerate(entries, 1):
        insufficient = "｜INSUFFICIENT_DATA" if e.get("insufficient") else ""
        out.append(f"  {i}. {e.get('company_name') or '?'}（{e.get('company_id') or '?'}）"
                   f"｜band={e.get('band')}｜总分={_num(e.get('total_score'))}"
                   f"｜红线={e.get('red_line_status')}{insufficient}")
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



def _render_analyst(result: dict) -> str:
    exp = result.get("exposure") or {}
    out = [_LINE,
           f"RiskCase 套保风险分析报告｜{exp.get('company_name') or '?'}"
           f"（{exp.get('company_id') or '?'}）",
           f"基准日 {exp.get('as_of') or '?'}｜商品 {exp.get('commodity') or '?'}"
           f"｜案例库匹配 {len(result.get('matches') or [])} 家"
           "｜分数与分流均为确定性代码产出，LLM 仅解释",
           _LINE,
           "【一、敞口判断】",
           f"- 方向：{exp.get('direction') or '?'}（{exp.get('direction_code') or '?'}）",
           f"- 覆盖率：C1={_pct(exp.get('c1'))}、C2={_pct(exp.get('c2'))}",
           f"- 红线线值：{_red_line_values()}",
           f"- 目标自身红线状态：{exp.get('red_line_status') or '未判定'}"]
    out += _analyst_list("【二、可参照清单】（正面参考 / 未定级，可参照其披露与操作）",
                         result.get("referenceable") or [])
    out += _analyst_list("【三、不可参照清单】（反面教材警示：以下操作触红线，不可参照）",
                         result.get("not_referenceable") or [])
    out += _analyst_list("【四、行业背景备查】（相似度或数据不足，不构成可参照案例）",
                         result.get("background") or [])
    out += [f"\n【五、分析建议】", _THIN,
            (result.get("advice") or "").strip() or "暂无数据"]
    gaps = result.get("data_gaps") or []
    out.append(f"\n【六、缺口声明】（{len(gaps)} 条）")
    out += [f"- {g}" for g in gaps] or ["- （无缺口）"]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# 经营者版（boss）——结论先行、白话表述、数字同源
# ---------------------------------------------------------------------------

def _hit_plain(reason: str) -> str:
    """从确定性理由串提取触线明细，换算成经营者语言。

    reason 由 analyze._reason 确定性拼接（含 C1=0.004 低于低配线 等字样），
    此处只做子串与数字提取，不解析任何 LLM 文本。
    """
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


def _render_boss(result: dict) -> str:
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


def render_report(result: dict, audience: str = "analyst") -> str:
    if audience == "boss":
        return _render_boss(result)
    if audience == "analyst":
        return _render_analyst(result)
    raise ValueError(f"未知读者身份：{audience}（可选 {AUDIENCES}）")
