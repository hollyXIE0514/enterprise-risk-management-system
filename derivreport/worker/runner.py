"""worker/runner.py：图执行入口（M2/M4：checkpoint + 审核 interrupt）。

thread_id = task_id；N0→N6 生成草稿（N6 挂起等审核）；
resume(approve) → N7 出正式 PDF；resume(reject) → REVALIDATE 重跑 N5。
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path

from langgraph.types import Command

from deriv_report.config import settings
from deriv_report.graph.build import build_graph


def build_compiled(checkpointer=None):
    g = build_graph()
    if checkpointer is not None:
        return g.compile(checkpointer=checkpointer)
    return g.compile()


def _config(task_id: str) -> dict:
    return {"configurable": {"thread_id": task_id}}


def _invoke(app, payload, config: dict, on_progress=None) -> dict:
    """执行图；带进度回调时用 stream 逐节点上报，最终返回 state.values。"""
    if on_progress is None:
        return app.invoke(payload, config=config)
    for chunk in app.stream(payload, config=config, stream_mode="updates"):
        for node in chunk:
            if node == "__interrupt__":
                continue
            try:
                on_progress(str(node))
            except Exception:
                pass  # 进度上报失败不影响主流程
    return app.get_state(config).values


def run_report(
    task_id: str,
    case_path: str | Path,
    deriv_path: str | Path,
    report_type: str = "HEDGE_STRATEGY_EVAL",
    checkpointer=None,
    on_progress=None,
    report_edition: str = "detailed",
    online_mode: bool = False,
) -> dict:
    """跑 N0→N6，在审核处挂起，返回草稿 state（含 result/html，无 output_paths）。"""
    from deriv_report.report_spec import normalize_edition

    edition = normalize_edition(report_edition)
    app = build_compiled(checkpointer)
    overrides = {}
    root = os.environ.get("WORKBENCH_REPORT_ROOT")
    if root and report_type in ("SYNTHETIC_MULTIBATCH", "SYNTHETIC_FUTURES"):
        # Only paired copies created by the local workbench use deterministic claims.
        directory = Path(root).resolve() / task_id
        if (task_id.startswith("REVIEW-") and directory.parent == Path(root).resolve()
                and Path(case_path).resolve() == directory/"case-v3.json"
                and Path(deriv_path).resolve() == directory/"derivative-v3.json"):
            # 只有本轮任务明确在线且开关与密钥同时可用才允许主链路写作；离线复核保持零模型调用。
            is_ai = task_id.endswith("-ai") and report_type == "SYNTHETIC_MULTIBATCH"
            writing = (bool(online_mode) and os.environ.get("WORKBENCH_MAIN_CHAIN_AI") == "1"
                       and bool(settings.DEEPSEEK_API_KEY or os.environ.get("WORKBENCH_MODEL_KEY")))
            overrides = dict(local_simulation=True, workspace_copy=True, debate_enabled=True,
                             online_mode=bool(online_mode) or is_ai,
                             model_writing=writing,
                             research_ai=is_ai)
    return _invoke(
        app,
        {
            **overrides,
            "online_mode": bool(online_mode) or bool(overrides.get("research_ai")),
            "task_id": task_id,
            "report_type": report_type,
            "report_edition": edition,
            "input_refs": {
                "case_bundle_path": str(case_path),
                "derivative_bundle_path": str(deriv_path),
            },
        },
        config=_config(task_id),
        on_progress=on_progress,
    )


def resume_report(
    task_id: str,
    decision: str,
    checkpointer=None,
    feedback: str = "",
    targets: list[str] | None = None,
    edit_payload: dict | None = None,
    reviewer: str = "",
    release_override: dict | None = None,
    on_progress=None,
) -> dict:
    """审核后恢复：approve → N8；edit → N7b；reject → N2。"""
    app = build_compiled(checkpointer)
    payload: dict = {
        "decision": decision,
        "feedback": feedback,
        "targets": targets or [],
    }
    if edit_payload:
        payload["edit_payload"] = edit_payload
    if release_override:
        payload["release_override"] = release_override
    if reviewer:
        payload["reviewer"] = reviewer
        payload["signed_at"] = (
            datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        )

    return _invoke(
        app,
        Command(resume=payload),
        config=_config(task_id),
        on_progress=on_progress,
    )
