"""N4：渲染回填（确定性）。

双轨产出（P2 过渡）：
- `sections`：已解析数值的纯文本（HTML 旧链路 + 既有测试使用）；
- `doc_model`：结构化文档模型（text / value / ref 片段 + 图/表 + 编号），供 Typst 与编辑器消费。

doc_model 只带 `ref` 不带数字；未命中仍在 sections 侧抛错（保持 fail-closed）。
"""

from __future__ import annotations

from ...render.doc_builder import build_doc_model
from ...render.placeholders import PlaceholderError, PlaceholderResolver
from ..state import ReportState, get_view


def n4_render(state: ReportState) -> dict:
    view = get_view(state)
    claims = state.get("claims", [])
    resolver = PlaceholderResolver(view)

    sections: list[dict] = []
    provenance: dict = {}
    blocking: list[dict] = []
    for c in claims:
        try:
            rendered = resolver.resolve(c["claim_text"])
        except PlaceholderError as e:
            # 逐条解析：单条占位符未命中只标记该条，不阻断整体出稿
            blocking.append(
                {
                    "claim_id": c["claim_id"],
                    "rule_id": "N4_PLACEHOLDER",
                    "reason": str(e),
                    "severity": "BLOCKING",
                }
            )
            continue
        sections.append(
            {
                "section_id": c["section_id"],
                "claim_id": c["claim_id"],
                "subsection": c.get("subsection", ""),
                "role": c.get("role", "body"),
                "text": rendered,
            }
        )
        provenance[c["claim_id"]] = rendered

    # 结构化文档模型：只带 ref，不带数字（表格与图的编号在此回填）
    doc = build_doc_model(
        view,
        claims,
        task_id=state.get("task_id") or view.meta.task_id,
        report_date=view.market_snapshot.as_of.isoformat(),
        report_type=state.get("report_type", "HEDGE_STRATEGY_EVAL"),
        futures_demo=state.get("local_simulation", False),
        report_edition=state.get("report_edition", "detailed"),
    )

    return {
        "sections": sections,
        "provenance": provenance,
        "blocking": blocking,
        "doc_model": doc.model_dump(),
        "numbering": doc.numbering,
        "doc_notes": doc.notes,
    }
