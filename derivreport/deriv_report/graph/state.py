"""ReportState：LangGraph 图状态（v4.0 §5.1）。

thread_id = task_id；claims 用 `add` reducer 追加；N3 原地更新返回替换指令。
节点保持 `(state) -> dict` 纯函数，不依赖 LangGraph 内部对象。
"""

from __future__ import annotations

from typing import Any, Optional, TypedDict

from ..contracts.logical import LogicalView
from ..contracts.result import DerivReportResultV1


class ReportState(TypedDict, total=False):
    local_simulation: bool  # Deterministic synthetic claims and tables
    online_mode: bool  # 本轮任务明确选择在线分析；离线任务禁止调用任何模型入口
    research_ai: bool  # Explicit opt-in for the separate paired report task
    model_writing: bool  # Main-chain LLM writing on top of research-v3 base claims
    workspace_copy: bool  # Use normal persistence for a separate editable review task
    # ---- 标识 ----
    task_id: str
    report_type: str
    report_edition: str  # detailed（12章）/ lite（精炼版：封面要素卡+8章）
    thread_id: str

    # ---- 输入 ----
    input_refs: dict[str, Any]  # 两包 bundle_id / sha256 / schema_version / outcome

    # ---- 版本四元组（+ rules_version / contract_version）----
    versions: dict[str, str]

    # ---- 入口（N0 产出）----
    logical_view: Any            # LogicalView 或 dict（checkpoint 序列化后为 dict）
    indexes: dict[str, Any]     # 四索引：ref_id/case_id/path_id/field_path
    gap_codes: list[str]
    outcome: str
    injection_findings: list[str]  # N0 注入扫描命中（untrusted 字段）

    # ---- 规划（N1 产出）----
    section_map: dict[str, Any]
    matrix: list[dict]
    buckets: dict[str, Any]
    writing_guide: dict[str, Any]

    # ---- 主张（N2 产出；驳回重生成时整体覆盖）----
    claims: list[dict]
    claims_gap: list[str]          # N2 单章生成失败、补跑后仍缺失的章节
    claims_autofixed: list[str]    # N2 自动修复的锚点记录（v8-C）
    llm_used: bool                 # 本次生成是否真的调用了 LLM（v8-D）
    budget_exceeded: bool          # 是否触发单任务 token 预算闸
    semantic: dict                 # N5.5 引用语义核验结果（只进核查空间）

    # ---- 辩论（N3 产出）----
    debate_enabled: bool          # 显式开关（覆盖 report_type 默认矩阵）
    debate_records: list[dict]    # 逐条辩论记录（角色/轮次/锚点/判定）
    debate_summary: dict          # 候选数 / 三态计数 / 引擎
    removed_claims: list[dict]    # 因 FAIL 或核验失败被移除的主张（透明披露）

    # ---- 审核反馈（人工驳回时注入，驱动 N2 重新生成）----
    review_feedback: str
    review_targets: list[str]  # 只重生成这些章节（空=全部重生成）

    # ---- 渲染（N4 产出）----
    sections: list[dict]
    provenance: dict[str, Any]

    # ---- 文档模型（N4 产出；报告内容的结构化真相源）----
    doc_model: dict[str, Any]
    numbering: dict[str, str]
    doc_notes: list[str]

    # ---- 排版产物（N7a；只存路径与哈希，不把全文塞进 checkpoint）----
    typ_path: str
    typ_sha256: str
    draft_pdf: Optional[str]
    draft_artifacts: dict[str, str]
    page_map: dict[str, int]      # block_id → 页码（编辑视图 ↔ 印刷预览）
    compile_log: list[str]

    # ---- 编辑（N7b；P4）----
    edit_payload: dict[str, Any]   # {"blocks": [...], "base_revision": "..."}
    edit_report: dict[str, Any]    # 守卫结果（E01–E14）
    edit_ok: bool
    edit_round: int
    edit_revision: str

    # ---- 核验（N5 产出）----
    verification_records: list[dict]
    blocking: list[dict]
    removable: list[dict]

    # ---- 定稿（N6 产出）----
    result: Optional[DerivReportResultV1]
    review_decision: Optional[str]
    html: str                    # N6 产出的 HTML（报告预览）
    output_paths: dict[str, Any]  # N8 产出的输出文件路径

    # ---- 发布（N8）----
    signature: dict[str, Any]     # 审核人 / 签批时间 / 版本六元组 / 内容哈希
    report_hash: str              # 正式件 PDF 字节哈希
    release_override: dict[str, Any]  # B 方案：阻断项放行记录 {reviewer, reason, at}
    publish_blocked: bool         # 发布被阻断（存在 BLOCKING 发现且未放行）
    versions: dict[str, str]      # 版本六元组

    # ---- 运行 ----
    budget: dict[str, Any]
    trace_id: str
    node_fingerprints: dict[str, str]


def model_calls_allowed(state: ReportState) -> bool:
    """本轮任务是否允许触达外部模型；独立研究稿副本视为一次显式在线授权。"""
    if state.get("research_ai"):
        return True
    return bool(state.get("online_mode") and state.get("model_writing"))


def get_view(state: ReportState) -> LogicalView:
    """取 LogicalView（checkpoint 中存 JSON 字符串，读取时重建）。"""
    v = state.get("logical_view")
    if v is None:
        raise ValueError("logical_view 缺失")
    if isinstance(v, LogicalView):
        return v
    if isinstance(v, str):
        return LogicalView.model_validate_json(v)
    return LogicalView.model_validate(v)


def get_result(state: ReportState) -> Optional[DerivReportResultV1]:
    """取 DerivReportResultV1（checkpoint 中存 JSON 字符串，读取时重建）。"""
    v = state.get("result")
    if v is None:
        return None
    if isinstance(v, DerivReportResultV1):
        return v
    if isinstance(v, str):
        return DerivReportResultV1.model_validate_json(v)
    return DerivReportResultV1.model_validate(v)


def live_record(state: ReportState) -> dict:
    """Validated online material travels with the signed paired inputs, including editor copies."""
    if (not state.get("local_simulation") or state.get("research_ai")
            or state.get("report_type")!="SYNTHETIC_MULTIBATCH"):
        return {}
    return (get_view(state).pricing_result.parameters or {}).get("online_research", {})
