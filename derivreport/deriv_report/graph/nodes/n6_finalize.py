"""N6：定稿（确定性）。

失败汇总 + 结果组装（DerivReportResultV1）+ HTML 章节组装（12 章）。
"""

from __future__ import annotations

from langgraph.types import interrupt

from ...claims.builder import PROMPT_VERSION
from ...config import settings
from ...contracts.logical import AnchorType, ChapterStatus, Outcome
from ...contracts.result import (
    CHAPTER_TITLES,
    Chapter,
    ClaimMapping,
    DerivReportResultV1,
    RemovedClaim,
    Versions,
)
from ...render.html import render_report_html
from ..state import ReportState, get_view

_ANCHOR_BY_CLAIM_TYPE = {
    "MODEL_RESULT": "MODEL_RUN",
    "CASE_CONCLUSION": "CASE",
    "FACT": "FACT",
    "DISCLAIMER": "STATIC",
    "MODEL_INTERPRETATION": "MODEL_RUN",
}


def n6_finalize(state: ReportState) -> dict:
    view = get_view(state)
    claims = state.get("claims", [])
    sections = state.get("sections", [])

    from ...report_spec import (
        LITE_CHAPTER_TITLES,
        LITE_TEMPLATE_VERSION,
        REPORT_EDITION_LITE,
        normalize_edition,
    )

    edition = normalize_edition(state.get("report_edition"))
    if edition == REPORT_EDITION_LITE:
        headings = dict(LITE_CHAPTER_TITLES)
    else:
        from ...claims.futures_demo import titles
        from ...claims.comparison import TITLES, TYPE
        from ...claims.research import headings as research_headings
        headings = research_headings(view, TITLES) if state.get("report_type") == TYPE and state.get("local_simulation") else (
            titles() if state.get("local_simulation") else CHAPTER_TITLES)
    chapters = [
        Chapter(chapter_id=cid, title=title, status=ChapterStatus.CONTENT)
        for cid, title in headings.items()
    ]

    mappings = [
        ClaimMapping(
            claim_id=c["claim_id"],
            section_id=c["section_id"],
            anchor_type=AnchorType(_ANCHOR_BY_CLAIM_TYPE.get(c["claim_type"], "FACT")),
            refs=c["anchor_refs"],
        )
        for c in claims
    ]

    from ..state import live_record
    live = live_record(state)
    versions = Versions(
        code="0.2.0",
        prompt="online-multibatch-v1" if live else PROMPT_VERSION,
        model=live["usage"]["model"] if live else (settings.DEEPSEEK_MODEL if settings.DEEPSEEK_API_KEY or state.get("llm_used") else "none"),
        contract="v1-provisional",
        rules="1.0.0",
        template=(f"lite-{LITE_TEMPLATE_VERSION}" if edition == REPORT_EDITION_LITE else settings.TEMPLATE_VERSION),
        typst=settings.TYPST_VERSION,
    )

    removed = [
        RemovedClaim(
            claim_id=str(item.get("claim_id", "")),
            text=str(item.get("text", "")),
            reason=str(item.get("reason", "")),
        )
        for item in (state.get("removed_claims") or [])
    ]

    result = DerivReportResultV1(
        report_id=f"RPT-{state['task_id']}",
        report_bundle_id=f"RB-{state['task_id']}",
        task_id=state["task_id"],
        case_bundle_id=view.case_bundle_id,
        derivative_bundle_id=view.derivative_bundle_id,
        report_type=state.get("report_type", "HEDGE_STRATEGY_EVAL"),
        outcome=Outcome.SUCCESS,
        chapters=chapters,
        claim_mappings=mappings,
        removed_claims=removed,
        versions=versions,
        llm_usage_flag=bool(state.get("llm_used")) and not live.get("usage",{}).get("test",False),
        synthetic_flag=True,
    )

    doc = None
    raw_doc = state.get("doc_model")
    if raw_doc:
        try:
            from ...contracts.doc_model import DocModel

            doc = DocModel.model_validate(raw_doc)
        except Exception:
            doc = None

    if doc is not None:
        from ...render.typst import build_data

        data = build_data(
            view,
            report_date=view.market_snapshot.as_of.isoformat(),
            task_id=state["task_id"],
        )
        html = render_report_html(view, doc, data, state["task_id"])
    else:
        html = "<html><body><p>文档模型缺失，无法生成预览。</p></body></html>"

    # 存 JSON 字符串：避免 msgpack 序列化 pydantic 枚举失真
    return {
        "result": result.model_dump_json(),
        "html": html,
        "versions": versions.six_tuple(),
    }


def review_gate(state: ReportState) -> dict:
    """人工审核挂起：approve / edit / reject / abort。

    resume 载荷：
      {"decision": "approve", "reviewer": "张三"}
      {"decision": "edit", "edit_payload": {"blocks": [...], "base_revision": "..."}}
      {"decision": "reject", "feedback": "...", "targets": ["S07"]}
    """
    payload = interrupt(
        {
            "review": {
                "task_id": state["task_id"],
                "report_id": f"RPT-{state['task_id']}",
                "draft": True,
                "edit_round": state.get("edit_round", 0),
                "edit_ok": state.get("edit_ok"),
            }
        }
    )
    # 兼容两种 resume 值：字符串 "approve"/"reject"，或结构化 dict
    if isinstance(payload, dict):
        return {
            "review_decision": payload.get("decision", "reject"),
            "review_feedback": payload.get("feedback", ""),
            "review_targets": payload.get("targets") or [],
            "edit_payload": payload.get("edit_payload") or {},
            # B 方案：阻断项放行必须带 release_override（审核人 + 理由 + 时间）
            "release_override": payload.get("release_override") or {},
            "signature": payload.get("signature")
            or {
                "reviewer": payload.get("reviewer", ""),
                "signed_at": payload.get("signed_at", ""),
            },
        }
    return {"review_decision": payload}
