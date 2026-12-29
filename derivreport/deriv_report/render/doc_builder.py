"""render/doc_builder.py：claims + 逻辑视图 → Document Model（P2）。

职责：把"要写什么"定稿成结构化块，不涉及任何排版。
图/表由确定性代码生成并挂到章节，表格必须绑定 owner_claim（E14）。
"""

from __future__ import annotations

from typing import Any, Callable

from ..contracts.doc_model import Block, Column, DocModel, Row, Segment
from ..contracts.logical import LogicalView
from ..contracts.result import CHAPTER_TITLES
from ..report_spec import CHAPTER_BY_ID, SECTION_BY_ID, SUB_BY_ID
from .charts import (
    case_shock_comparison,
    clause_match_matrix,
    company_profile_chart,
    demand_layer_chart,
    exposure_sensitivity,
    payoff_diagram,
    price_history,
    risk_path_diagram,
    scenario_comparison,
)
from .inline import split_ref
from .labels import (
    company_short,
    commodity_zh,
    coverage_note,
    legs_text,
    payoff_note,
    structure_detail,
    structure_zh,
    subtitle as subtitle_label,
)
from .numbering import assign_numbers

#: 章节 → (图函数, chart_id, 图注)
CHAPTER_FIGURES: dict[str, tuple[Callable[[LogicalView], str], str, str]] = {
    "S02": (company_profile_chart, "fig_s02", "企业画像结构"),
    "S03": (risk_path_diagram, "fig_s03", "风险传导路径：三层因子到毛利挤压"),
    "S04": (demand_layer_chart, "fig_s04", "需求分层与优先级"),
    "S05": (case_shock_comparison, "fig_s05", "可比案例冲击幅度对比"),
    "S06": (clause_match_matrix, "fig_s06", "风险—条款匹配矩阵"),
    "S07": (payoff_diagram, "fig_s07", "领式期权组合损益结构"),
    "S08": (price_history, "fig_s08", "碳酸锂期货主连收盘价走势"),
    "S09": (scenario_comparison, "fig_s09", "三情景下对冲前后现金流对比"),
    "S11": (exposure_sensitivity, "fig_s11", "敞口成本敏感性"),
}

CONTRACT_RUN = "__contract__"  # 合约条款的伪运行号（与 typst.py 保持一致）

#: 情景枚举 → 中文（报告正文不出现英文枚举）
_SCENARIO_ZH = {
    "PESSIMISTIC": "悲观情景",
    "NEUTRAL": "中性情景",
    "OPTIMISTIC": "乐观情景",
    "STRESS": "压力情景",
    "BASE": "基准情景",
}


# ---------------------------------------------------------------------------
# 片段工厂
# ---------------------------------------------------------------------------


def value_segment(ns: str, ref: str, field: str = "", fmt: str = "full") -> Segment:
    return Segment(t="value", ns=ns, ref=ref, field=field or None, fmt=fmt)


def ref_segment(kind: str, target: str) -> Segment:
    return Segment(t="ref", kind=kind, target=target)


def text_segment(text: str) -> Segment:
    return Segment(t="text", v=text)


def mr_ref(ref: str, fmt: str = "full") -> Segment:
    """`CALC-001.price` → value 片段。"""
    run_id, field_name = split_ref(ref)
    return value_segment("mr", run_id, field_name, fmt)


# ---------------------------------------------------------------------------
# 表格
# ---------------------------------------------------------------------------


def _has(data: dict | None, run_id: str, field_name: str) -> bool:
    """未提供 data 时按"存在"处理：由编译期 fail-closed 兜底，避免两处判断漂移。"""
    if data is None:
        return True
    return field_name in (data.get("model", {}).get(run_id) or {})


def _cell(segs: list[Segment]) -> list[Segment]:
    return segs or [text_segment("—")]


def _futures_summary(view: LogicalView, block_id: str, owner: str) -> Block:
    fields = [
        ("采购总量", "gross", "含已锁价部分"),
        ("已锁价", "locked", "从采购总量扣除"),
        ("未锁价", "opened", "仍受原料价格影响"),
        ("已有保护", "existing", "单独扣除，避免重复覆盖"),
        ("可指定量", "eligible", "未锁价量减已有保护"),
        ("新增期货", "notional_quantity", "合成多头合约"),
        ("剩余敞口", "residual", "可指定量减新增期货"),
    ]
    rows = [Row(row_id=f"R{i}", cells={
        "kpi": [text_segment(label)], "value": [value_segment("mr", view.pricing_result.run_id, field)],
        "note": [text_segment(note)]}) for i, (label, field, note) in enumerate(fields, 1)]
    return Block(block_id=block_id, type="table", chapter_id="S01", table_id="tab_kpi",
                 owner_claim_id=owner, origin="system", caption="仿真采购台账与新增套期数量",
                 columns=[Column(key="kpi", label="项目", width="1fr"),
                          Column(key="value", label="数量", align="right", width="1fr"),
                          Column(key="note", label="计算口径", width="2fr")], rows=rows)


def _kpi_table(view: LogicalView, data: dict | None, *, block_id: str, chapter_id: str, owner: str) -> Block:
    pr_run = view.pricing_result.run_id
    cov_run = view.coverage_check.run_id
    underlying = view.contract_terms.underlying or "LC"

    def mr_cell(run_id: str, field_name: str) -> list[Segment]:
        return _cell([mr_ref(f"{run_id}.{field_name}")] if _has(data, run_id, field_name) else [])

    rows = [
        Row(row_id="R1", cells={"kpi": [text_segment("标的")], "value": [text_segment(f"{commodity_zh(view)}（{underlying}）")], "note": [text_segment("期货标的")]}),
        Row(row_id="R2", cells={"kpi": [text_segment("产品结构")], "value": [text_segment(structure_detail(view))], "note": [text_segment(legs_text(view) or "单腿")]}),
        Row(row_id="R3", cells={"kpi": [text_segment("名义量")], "value": mr_cell(CONTRACT_RUN, "notional_quantity"), "note": [text_segment(coverage_note(view))]}),
        Row(row_id="R4", cells={"kpi": [text_segment("覆盖率")], "value": mr_cell(cov_run, "coverage_ratio"), "note": [text_segment("名义量除以外部采购量")]}),
        Row(row_id="R5", cells={"kpi": [text_segment("净权利金")], "value": mr_cell(pr_run, "price"), "note": [text_segment("单位权利金")]}),
        Row(row_id="R6", cells={"kpi": [text_segment("最大损失")], "value": mr_cell(pr_run, "max_loss"), "note": [text_segment(payoff_note(view))]}),
        Row(row_id="R7", cells={"kpi": [text_segment("盈亏平衡价")], "value": mr_cell(pr_run, "breakeven"), "note": [text_segment("执行价加净权利金")]}),
    ]
    return Block(
        block_id=block_id,
        type="table",
        chapter_id=chapter_id,
        table_id="tab_kpi",
        owner_claim_id=owner,
        origin="system",
        caption="关键指标概览",
        columns=[
            Column(key="kpi", label="指标", align="left", width="1.0fr"),
            Column(key="value", label="数值", align="right", width="1.2fr"),
            Column(key="note", label="说明", align="left", width="1.6fr"),
        ],
        rows=rows,
    )


def _terms_table(view: LogicalView, data: dict | None, *, block_id: str, chapter_id: str, owner: str) -> Block:
    """S07 条款表：把选择的合约条款逐项摊开（含单位权利金）。"""
    pr_run = view.pricing_result.run_id
    underlying = view.contract_terms.underlying or "LC"

    def mr_cell(run_id: str, field_name: str) -> list[Segment]:
        return _cell([mr_ref(f"{run_id}.{field_name}")] if _has(data, run_id, field_name) else [])

    rows = [
        Row(row_id="R1", cells={"item": [text_segment("标的")], "value": [text_segment(f"{commodity_zh(view)}（{underlying}）")], "note": [text_segment("期货标的")]}),
        Row(row_id="R2", cells={"item": [text_segment("结构")], "value": [text_segment(structure_detail(view))], "note": [text_segment("腿结构")]}),
        Row(row_id="R3", cells={"item": [text_segment("买入看涨执行价")], "value": mr_cell(CONTRACT_RUN, "buy_call_strike"), "note": [text_segment("成本上限")]}),
        Row(row_id="R4", cells={"item": [text_segment("卖出看跌执行价")], "value": mr_cell(CONTRACT_RUN, "sell_put_strike"), "note": [text_segment("权利金对冲腿")]}),
        Row(row_id="R5", cells={"item": [text_segment("到期日")], "value": [value_segment("static", "EXPIRY_DATE")], "note": [text_segment("现金结算")]}),
        Row(row_id="R6", cells={"item": [text_segment("名义数量")], "value": mr_cell(CONTRACT_RUN, "notional_quantity"), "note": [text_segment("试点规模")]}),
        Row(row_id="R7", cells={"item": [text_segment("单位权利金")], "value": mr_cell(pr_run, "price"), "note": [text_segment("每吨净支出")]}),
        Row(row_id="R8", cells={"item": [text_segment("权利金总额")], "value": mr_cell(pr_run, "premium_total"), "note": [text_segment("一次性支出")]}),
        Row(row_id="R9", cells={"item": [text_segment("最大损失")], "value": mr_cell(pr_run, "max_loss"), "note": [text_segment("卖出看跌腿义务")]}),
        Row(row_id="R10", cells={"item": [text_segment("盈亏平衡价")], "value": mr_cell(pr_run, "breakeven"), "note": [text_segment("执行价加净权利金")]}),
    ]
    return Block(
        block_id=block_id,
        type="table",
        chapter_id=chapter_id,
        table_id="tab_terms",
        owner_claim_id=owner,
        origin="system",
        caption="拟议合约条款",
        columns=[
            Column(key="item", label="条款", align="left", width="1.1fr"),
            Column(key="value", label="取值", align="right", width="1.2fr"),
            Column(key="note", label="说明", align="left", width="1.5fr"),
        ],
        rows=rows,
    )


def _scenario_table(view: LogicalView, data: dict | None, *, block_id: str, chapter_id: str, owner: str,
                    futures_demo: bool = False) -> Block | None:
    if not view.scenarios:
        return None

    def num_cell(run_id: str, field_name: str) -> list[Segment]:
        return _cell([mr_ref(f"{run_id}.{field_name}", fmt="num")] if _has(data, run_id, field_name) else [])

    rows: list[Row] = []
    for idx, scenario in enumerate(view.scenarios, start=1):
        run_id = scenario.run_id
        rows.append(
            Row(
                row_id=f"R{idx}",
                cells={
                    "scenario": [text_segment(_SCENARIO_ZH.get(scenario.scenario_type or "", scenario.scenario_type or run_id))],
                    "terminal": num_cell(run_id, "terminal_price"),
                    "unhedged": num_cell(run_id, "unhedged_cashflow"),
                    "payoff": num_cell(run_id, "futures_payoff" if futures_demo else "option_payoff"),
                    "hedged": num_cell(run_id, "hedged_cashflow"),
                    "saving": num_cell(run_id, "cost_saving"),
                },
            )
        )

    return Block(
        block_id=block_id,
        type="table",
        chapter_id=chapter_id,
        table_id="tab_scenario",
        owner_claim_id=owner,
        origin="system",
        caption="三类情景现金流对比",
        columns=[
            Column(key="scenario", label="情景", align="left", width="0.85fr"),
            Column(key="terminal", label="终端价（元/吨）", align="right", width="1.02fr"),
            Column(key="unhedged", label="未对冲（万元）", align="right", width="1.02fr"),
            Column(key="payoff", label="期货盈亏（万元）" if futures_demo else "期权赔付（万元）", align="right", width="1.02fr"),
            Column(key="hedged", label="对冲后（万元）", align="right", width="1.02fr"),
            Column(key="saving", label="成本节约（万元）", align="right", width="1.02fr"),
        ],
        rows=rows,
    )


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def _figure_caption(chapter_id: str, view: LogicalView, default: str) -> str:
    """图注随案例变化：结构/品种不写死。"""
    if chapter_id == "S07":
        return f"{structure_zh(view)}期权组合损益结构"
    if chapter_id == "S08":
        return f"{commodity_zh(view)}期货主连收盘价走势"
    return default


def _chapter_owner(claims: list[dict]) -> str | None:
    """章节主责 claim：优先非免责类，其次任意 claim。"""
    for claim in claims:
        if claim.get("claim_type") != "DISCLAIMER":
            return claim.get("claim_id")
    return claims[0].get("claim_id") if claims else None


def build_doc_model(
    view: LogicalView,
    claims: list[dict],
    *,
    task_id: str,
    report_date: str,
    report_type: str = "HEDGE_STRATEGY_EVAL",
    data: dict | None = None,
    futures_demo: bool = False,
    report_edition: str = "detailed",
) -> DocModel:
    """把 claims 与视图装配成可渲染的 Document Model。"""
    from ..report_spec import REPORT_EDITION_LITE, normalize_edition

    if normalize_edition(report_edition) == REPORT_EDITION_LITE:
        from .lite import build_doc_model as build_lite_doc_model

        return build_lite_doc_model(
            view, claims, task_id=task_id, report_date=report_date, report_type=report_type
        )
    from .inline import parse_segments

    blocks: list[Block] = []
    notes: list[str] = []
    seq = 0

    def next_id(prefix: str) -> str:
        nonlocal seq
        seq += 1
        return f"{prefix}{seq:04d}"

    grouped: dict[str, list[dict]] = {}
    for claim in claims:
        grouped.setdefault(claim.get("section_id", "S01"), []).append(claim)

    from ..claims.futures_demo import titles
    from ..claims.comparison import TYPE, TITLES
    multi = futures_demo and report_type == TYPE
    from ..claims import research
    full = multi and research.enabled(view)
    headings = research.headings(view, TITLES) if multi else titles() if futures_demo else CHAPTER_TITLES
    for chapter_id, title in headings.items():
        chapter_claims = grouped.get(chapter_id, [])
        chapter = CHAPTER_BY_ID.get(chapter_id)
        section_ids = [
            f"{chapter_id}.{section.key.split('.')[-1]}" for section in (chapter.sections if chapter else ())
        ]
        # 旧数据兼容：LLM 的 subsection 是自由文本，按出现顺序映射到 spec 小节
        text_to_section: dict[str, str] = {}

        def resolve_section(claim: dict) -> tuple[str | None, str | None]:
            explicit = claim.get("section")
            if explicit in SECTION_BY_ID:
                section_id = explicit
            else:
                label = (claim.get("subsection") or "").strip()
                if not label:
                    # 无小节信息 → 归入本章第一节（导语性质）
                    section_id = section_ids[0] if section_ids else None
                elif label in text_to_section:
                    section_id = text_to_section[label]
                else:
                    used = set(text_to_section.values())
                    mapped = next((sid for sid in section_ids if sid not in used), None)
                    if mapped:
                        text_to_section[label] = mapped
                        section_id = mapped
                    else:
                        # 溢出（小节数超过 spec）归入最后一节，避免回头重复 1.1
                        section_id = section_ids[-1] if section_ids else None

            sub = claim.get("sub")
            if sub in SUB_BY_ID:
                return section_id, sub
            return section_id, None

        blocks.append(
            Block(block_id=next_id("B"), type="chapter", chapter_id=chapter_id, segments=[text_segment(title)])
        )

        # 先定节，再按 spec 顺序稳定排序：避免同一小节标题在乱序输入下重复出现
        ordered: list[tuple[int, int, dict, str | None, str | None]] = []
        index_of = {sid: i for i, sid in enumerate(section_ids)}
        for position, claim in enumerate(chapter_claims):
            section_id, sub_id = resolve_section(claim)
            ordered.append((index_of.get(section_id, 999), position, claim, section_id, sub_id))
        ordered.sort(key=lambda item: (item[0], item[1]))

        for _order, _pos, claim, section_id, sub_id in ordered:
            segments = [Segment(**seg) for seg in parse_segments(claim.get("claim_text", ""))]
            blocks.append(
                Block(
                    block_id=next_id("B"),
                    type="paragraph",
                    chapter_id=chapter_id,
                    claim_id=claim.get("claim_id"),
                    owner_claim_id=claim.get("claim_id"),
                    role="lead" if claim.get("role") == "lead" else "body",
                    subsection=claim.get("subsection") or None,
                    section_id=None if futures_demo and not full else section_id,
                    sub_id=sub_id,
                    segments=segments,
                    origin="system" if futures_demo and not claim.get("research_ai") else "ai",
                )
            )

        owner = _chapter_owner(chapter_claims)
        if full:
            from .research import add_exhibits
            end = len(blocks)
            add_exhibits(view, chapter_id, owner, next_id, blocks)
            # Follow each exhibit with its interpretation, in the editor and both exports.
            exhibit_count = len(blocks) - end
            first = end - len(ordered)
            if chapter_id == "S08" and view.pricing_result.parameters.get("pricing_disclosure"):
                from .research import pricing_layout
                blocks[first:] = pricing_layout(blocks[first:end],blocks[end:])
                continue
            for i in range(exhibit_count):
                at = first + (i+1)*len(ordered)//(exhibit_count+1) + i
                blocks.insert(at, blocks.pop(end+i))
            continue
        if multi:
            if chapter_id in ("S06", "S09") and owner:
                blocks.append(_comparison_table(view, next_id("B"), chapter_id, owner))
            if chapter_id != "S08":
                continue
        elif futures_demo:
            if chapter_id == "S01" and owner:
                blocks.append(_futures_summary(view, next_id("B"), owner))
            if chapter_id == "S09" and owner:
                table = _scenario_table(view, data, block_id=next_id("B"), chapter_id=chapter_id,
                                        owner=owner, futures_demo=True)
                if table:
                    blocks.append(table)
            if chapter_id != "S08":
                continue

        # 表格（必须有 owner，否则跳过并记 note —— E14 的前置保证）
        if chapter_id == "S01":
            if owner:
                blocks.append(_kpi_table(view, data, block_id=next_id("B"), chapter_id=chapter_id, owner=owner))
            else:
                notes.append("S01 无可用 claim，跳过关键指标表（E14）")
        elif chapter_id == "S07":
            if owner:
                blocks.append(_terms_table(view, data, block_id=next_id("B"), chapter_id=chapter_id, owner=owner))
            else:
                notes.append("S07 无可用 claim，跳过合约条款表（E14）")
        elif chapter_id == "S09":
            if owner:
                table = _scenario_table(view, data, block_id=next_id("B"), chapter_id=chapter_id, owner=owner)
                if table:
                    blocks.append(table)
            else:
                notes.append("S09 无可用 claim，跳过情景现金流表（E14）")

        # 图
        if chapter_id in CHAPTER_FIGURES:
            _fn, chart_id, caption = CHAPTER_FIGURES[chapter_id]
            blocks.append(
                Block(
                    block_id=next_id("B"),
                    type="figure",
                    chapter_id=chapter_id,
                    chart_id=chart_id,
                    src=f"assets/{chart_id}.svg",
                    figure_caption=_figure_caption(chapter_id, view, caption),
                    origin="system",
                )
            )

    numbering = assign_numbers(blocks)

    return DocModel(
        task_id=task_id,
        report_date=report_date,
        report_type=report_type,
        company=view.company_profile.company_name,
        underlying=view.contract_terms.underlying or "LC",
        subtitle="碳酸锂购销风险与分期套保方案评估｜合成仿真" if full else "碳酸锂分期套保方案比较｜合成仿真" if multi else "碳酸锂采购期货套保仿真｜仅供测试" if futures_demo else subtitle_label(view),
        blocks=blocks,
        numbering=numbering.as_dict(),
        notes=notes + numbering.notes,
    )


def _comparison_table(view, block_id, chapter_id, owner):
    from ..claims.comparison import NAMES
    overview = chapter_id == "S06"
    if overview:
        headings = ["产品组合", "最差贡献", "权利金占用", "资金峰值"]
        records = [(r["label"], view.pricing_result.run_id,
                    [r["prefix"]+k for k in ("worst", "premium", "peak")])
                   for r in view.pricing_result.parameters["rows"]]
    else:
        headings = ["固定情景", "基准贡献", "方案贡献", "贡献变化", "资金峰值"]
        records = [(NAMES[s.conditional_label], s.run_id, ["before", "after", "change", "funding"])
                   for s in view.scenarios]
    columns = [Column(key=f"c{i}", label=h, align="right" if i else "left",
                      width="1fr" if i else ("1.9fr" if overview else "1.25fr"))
               for i, h in enumerate(headings)]
    rows = []
    for i, (name, run, keys) in enumerate(records):
        label = [text_segment(name)]
        if overview:
            parts = view.pricing_result.parameters["rows"][i]["parts"]
            if parts:
                label = []
                for part in parts:
                    label.append(text_segment(("、" if label else "") + part["name"]))
                    label.append(mr_ref(f"{run}.{part['quantity']}"))
        cells = {"c0":label}
        cells.update({f"c{j}":[mr_ref(f"{run}.{key}")] for j, key in enumerate(keys, 1)})
        rows.append(Row(row_id=f"R{i+1}", cells=cells))
    return Block(block_id=block_id, type="table", chapter_id=chapter_id, table_id="tab_"+chapter_id,
                 owner_claim_id=owner, origin="system", caption="多方案对照（万元）" if overview else "经营贡献与资金压力（万元）",
                 columns=columns, rows=rows)
