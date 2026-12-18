"""graph/progress.py：任务进度模型（v9-P3.5）。

把「状态 + 最近节点」映射成一条对外统一的进度：
主阶段 5 段（提交 → 生成 → 待审核 → 发布 → 完成），
生成阶段内部按节点给出百分比与文案；失败/撤销/阻断作为分支说明。

这里是纯函数，不碰数据库；API 负责补充 worker 存活、队列积压等信息。
"""

from __future__ import annotations

from datetime import datetime, timezone

#: 节点顺序、权重与展示名（权重合计 100）
NODES: tuple[tuple[str, str, int], ...] = (
    ("n0_receive_validate", "解析与校验", 5),
    ("n1_plan_structure", "规划章节结构", 10),
    ("n2_build_claims", "生成研究主张", 30),
    ("n3_debate", "正反辩论", 15),
    ("n4_render", "渲染报告", 10),
    ("n5_verify", "规则核验", 10),
    ("n6_finalize", "定稿", 5),
    ("n7a_typeset", "排版草稿", 10),
    ("n8_publish", "发布正式件", 5),
    ("n7b_apply_edit", "应用编辑", 0),
    ("review_gate", "等待审核", 0),
)

NODE_LABEL = {key: label for key, label, _ in NODES}
NODE_WEIGHT = {key: weight for key, _, weight in NODES}

#: 图里"上一个完成节点 → 下一个正在执行的节点"（stream updates 只在节点结束后上报，
#: 长节点如 N2 生成主张会跑几分钟，用"下一个节点"展示才符合实际）
NODE_NEXT = {
    "n0_receive_validate": "n1_plan_structure",
    "n1_plan_structure": "n2_build_claims",
    "n2_build_claims": "n3_debate",
    "n3_debate": "n4_render",
    "n4_render": "n5_verify",
    "n5_verify": "n6_finalize",
    "n6_finalize": "n7a_typeset",
    "n7a_typeset": "n8_publish",
}

STAGES = (
    ("submit", "已提交"),
    ("generating", "生成中"),
    ("review", "待审核"),
    ("publish", "发布中"),
    ("done", "已完成"),
)

FAIL_STATUSES = {
    "SYSTEM_ERROR",
    "VALIDATION_FAILED",
    "CONTRACT_VIOLATION",
    "FAILED",
}
RUNNING_STATUSES = {"QUEUED", "RUNNING", "REGENERATING", "PUBLISHING"}


def node_percent(node: str | None) -> int:
    """按"已完成到该节点"计算百分比（节点开始即计入该节点权重的一半）。"""
    if not node:
        return 0
    total = 0
    for key, _, weight in NODES:
        if key == node:
            return min(99, total + weight // 2)
        total += weight
    return 0


def _fmt_elapsed(seconds: float | None) -> str:
    if not seconds or seconds < 0:
        return ""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} 秒"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} 分 {sec} 秒"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} 小时 {minutes} 分"


def _stage_index(key: str) -> int:
    for idx, (k, _) in enumerate(STAGES):
        if k == key:
            return idx
    return 0


def compute_progress(
    task: dict,
    *,
    now: datetime | None = None,
    worker_alive: bool = False,
    queue_lag: int | None = None,
    blocking: int = 0,
) -> dict:
    """任务文档 → 进度响应（不查库）。"""
    now = now or datetime.now(timezone.utc)
    status = (task.get("status") or "QUEUED").upper()
    progress = task.get("progress") or {}
    node = progress.get("node") or ""
    created = task.get("created_at")
    finished = task.get("finished_at")
    if isinstance(created, str):
        try:
            created = datetime.fromisoformat(created)
        except ValueError:
            created = None
    if isinstance(finished, str):
        try:
            finished = datetime.fromisoformat(finished)
        except ValueError:
            finished = None
    if created is not None and created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if finished is not None and finished.tzinfo is None:
        finished = finished.replace(tzinfo=timezone.utc)
    elapsed = ((finished or now) - created).total_seconds() if created else None

    stage_key = "generating"
    detail = ""
    percent = 0

    if status in ("QUEUED",) and not node:
        stage_key = "submit"
        percent = 3
        detail = "排队中"
        if queue_lag:
            detail = f"排队中（前面还有 {queue_lag} 个任务）"
    elif status in FAIL_STATUSES:
        stage_key = "generating"
        percent = node_percent(node) if node else 10
        detail = f"失败：{task.get('outcome') or status}"
        if node:
            detail = f"失败于「{NODE_LABEL.get(node, node)}」（{task.get('outcome') or status}）"
    elif status in ("REGENERATING",):
        stage_key = "generating"
        percent = max(10, node_percent("n2_build_claims"))
        targets = ", ".join(task.get("review_targets") or [])
        detail = f"按审核意见重新生成{('：' + targets) if targets else ''}"
    elif status in ("REPORT_READY", "EDIT_REJECTED", "EDIT_QUEUED", "PUBLISH_BLOCKED"):
        stage_key = "review"
        percent = 90
        if node == "n8_publish":
            stage_key = "publish"
            percent = 96
            detail = "正在发布正式件"
        elif status == "EDIT_QUEUED":
            detail = "编辑保存中（守卫校验 + 重排）"
        elif status == "EDIT_REJECTED":
            detail = "上次保存被守卫拦下，请查看守卫面板后重新保存"
        elif status == "PUBLISH_BLOCKED":
            detail = f"存在 {blocking} 项阻断，待知情放行" if blocking else "发布被阻断"
        else:
            detail = f"草稿待审核（第 {int(task.get('edit_round') or 0)} 轮编辑）"
    elif status in ("FINAL", "REVOKED", "APPROVED"):
        stage_key = "done"
        percent = 100
        if status == "REVOKED":
            detail = f"已撤销（{task.get('revoked_by') or '—'}）"
        else:
            detail = f"已发布 v{task.get('report_version') or '1.0.0'}"
    elif status == "PUBLISHING":
        stage_key = "publish"
        percent = 96
        detail = "正在发布正式件"
    else:
        stage_key = "generating"
        percent = node_percent(node) if node else 5
        detail = NODE_LABEL.get(node, "生成中") if node else "生成中"

    if stage_key == "generating" and node and status not in FAIL_STATUSES:
        next_node = NODE_NEXT.get(node)
        if next_node:
            detail = f"正在{NODE_LABEL.get(next_node, next_node)}"
            percent = node_percent(next_node)
        else:
            detail = f"正在{NODE_LABEL.get(node, node)}"
            percent = node_percent(node)
    if status in ("FINAL",):
        percent = 100

    current_idx = _stage_index(stage_key)
    steps = []
    for idx, (key, label) in enumerate(STAGES):
        if idx < current_idx:
            state = "done"
        elif idx == current_idx:
            if stage_key == "done":
                state = "done"
            else:
                state = "failed" if status in FAIL_STATUSES else "current"
        else:
            state = "pending"
        steps.append({"key": key, "label": label, "state": state})

    return {
        "status": status,
        "stage": {"index": current_idx, "key": stage_key, "label": STAGES[current_idx][1]},
        "node": node,
        "node_label": NODE_LABEL.get(node, "") if node else "",
        "percent": percent,
        "elapsed_seconds": int(elapsed) if elapsed is not None else None,
        "elapsed_text": _fmt_elapsed(elapsed),
        "worker_alive": worker_alive,
        "queue_lag": queue_lag,
        "detail": detail,
        "steps": steps,
        "blocking": blocking,
        "edit_round": int(task.get("edit_round") or 0),
        "report_version": task.get("report_version") or "",
        "updated_at": (progress.get("at") or task.get("updated_at") or finished or now).isoformat()
        if hasattr(progress.get("at") or task.get("updated_at") or finished or now, "isoformat")
        else str(progress.get("at") or task.get("updated_at") or finished or now),
    }
