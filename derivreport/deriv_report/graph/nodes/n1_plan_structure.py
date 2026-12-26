"""N1：报告结构规划（确定性）。

12 章映射 + 风险-产品匹配矩阵 + 写作指南（字段目录，无 value）。
"""

from __future__ import annotations

from ...contracts.result import CHAPTER_TITLES
from ...render.placeholders import PlaceholderResolver
from ...render.terms import glossary
from ...writing import CHAPTER_GUIDE, DE_AI_RULES
from ..state import ReportState, get_view


def n1_plan_structure(state: ReportState) -> dict:
    view = get_view(state)
    from ...report_spec import (
        LITE_CHAPTER_TITLES,
        LITE_SECTION_TITLE,
        LITE_SPEC,
        REPORT_EDITION_LITE,
        normalize_edition,
    )

    edition = normalize_edition(state.get("report_edition"))

    if edition == REPORT_EDITION_LITE:
        headings = dict(LITE_CHAPTER_TITLES)
        lite_guide = {
            ch.chapter_id: {
                "title": ch.title,
                "question": ch.question,
                "sections": [f"{ch.chapter_id}.{s.key.split('.')[-1]}" for s in ch.sections],
                "section_titles": {f"{ch.chapter_id}.{s.key.split('.')[-1]}": s.title for s in ch.sections},
            }
            for ch in LITE_SPEC
        }
    else:
        # 12 章映射（S01-S12 恒存）
        from ...claims.futures_demo import titles
        from ...claims.comparison import TITLES, TYPE
        from ...claims.research import headings as research_headings
        headings = research_headings(view, TITLES) if state.get("report_type") == TYPE and state.get("local_simulation") else (
            titles() if state.get("local_simulation") else CHAPTER_TITLES)
    section_map = {
        cid: {"chapter_id": cid, "title": title, "status": "CONTENT"}
        for cid, title in headings.items()
    }

    # 风险-产品匹配矩阵（源自 design_rationale.clause_risk_mapping）
    matrix = [
        {"risk_id": risk_id, "clause_field": clause}
        for risk_id, clause in view.design_rationale.clause_risk_mapping.items()
    ]

    # 字段目录（六命名空间占位符路径，不含任何 value —— LLM 可用信息的封闭边界）
    resolver = PlaceholderResolver(view)
    snap = view.market_snapshot
    snap_fields = [
        f
        for f in ("spot_price", "futures_price", "historical_volatility", "implied_volatility")
        if getattr(snap, f, None) is not None
    ]
    field_catalog = {
        "mr": {rid: list(fields.keys()) for rid, fields in resolver.mr.items()},
        "case": {
            cid: ["event_name", "industry", "shock_magnitude", "shock_direction", "outcome"]
            for cid in resolver.cases.keys()
        },
        "snap": {snap.snapshot_id: snap_fields} if snap_fields else {},
        "fact": list(resolver.facts.keys()),
        "ctx": {eid: ["title", "publisher", "published_at"] for eid in resolver.ctx.keys()},
    }

    if edition == REPORT_EDITION_LITE:
        writing_guide = {
            "sections": list(LITE_CHAPTER_TITLES.keys()),
            "field_catalog": field_catalog,
            "matrix": matrix,
            "risk_path_ids": [p.path_id for p in view.risk_paths],
            "case_ids": [c.case_id for c in view.case_records],
            "chapter_guide": lite_guide,
            "section_titles": LITE_SECTION_TITLE,
            "de_ai_rules": DE_AI_RULES,
            "term_glossary": glossary(),
            "structure_note": (
                "精炼版模板 v0.2：封面方案要素卡＋八章（结论先行、风险画像与矛盾定位、工具与基准数据、"
                "采购/对冲模式再比较、方案结构与成本优化、报价明细、全价格区间情景模拟、备选方案对比）。"
                "严格沿用模板原指标：月采购敞口、净权利金、月度管理成本、有效成本带、全价格区间单位有效采购成本。"
                "卖出看跌腿是义务而非保护，禁止把卖出看跌描述为买入看跌或下行保护。"
            ),
            "naming_rule": "正文只写中文专业名词，不得出现英文字段名或缩写；数值一律用占位符，不手写。",
        }
    else:
        writing_guide = {
            "sections": list(CHAPTER_TITLES.keys()),
            "field_catalog": field_catalog,
            "matrix": matrix,
            "risk_path_ids": [p.path_id for p in view.risk_paths],
            "case_ids": [c.case_id for c in view.case_records],
            "chapter_guide": CHAPTER_GUIDE,
            "de_ai_rules": DE_AI_RULES,
            "term_glossary": glossary(),
            "structure_note": (
                "本方案为买入看涨 + 卖出看跌的领式结构：卖出看跌腿是义务而非保护，"
                "价格下行时企业须按看跌执行价承接采购，下行收益因此被让渡；"
                "禁止把卖出看跌描述为买入看跌或下行保护。"
            ),
            "naming_rule": "正文只写中文专业名词（如“现货价”“历史波动率”“伽马”），不得出现 spot_price、HV、IV 等英文字段名或缩写；数值一律用占位符，不手写。",
        }

    if (edition != REPORT_EDITION_LITE and state.get("local_simulation")
            and state.get("report_type") == TYPE):
        from ...claims.research import enabled
        if enabled(view):
            from ...claims.research_ai import adapt_guide
            adapt_guide(writing_guide, view)
    return {
        "section_map": section_map,
        "matrix": matrix,
        "buckets": {},
        "writing_guide": writing_guide,
    }
