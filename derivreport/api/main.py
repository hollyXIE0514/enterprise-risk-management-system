"""api/main.py：FastAPI 纯 API（M2：入队 + 从 Mongo 读结果）。

提交 → 入队 Redis Stream；worker 消费执行；结果落 Mongo；API 只读 Mongo。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import bcrypt
from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    PlainTextResponse,
    RedirectResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from api.security import Principal, create_token, decode_token, require_role
from deriv_report.contracts.result import CHAPTER_TITLES
from deriv_report.graph.progress import compute_progress
from deriv_report.store import audit, locks
from deriv_report.store import feedback as feedback_store
from deriv_report.store import quotas
from deriv_report.store.audit_package import load_package
from deriv_report.store.edit_snapshots import get_snapshot, list_snapshots, save_snapshot
from deriv_report.store.mongo import get_db
from deriv_report.store.redis import get_stream_client
from deriv_report.store.verification import load_snapshot
from worker.main import GROUP_TMPL, STREAM_TMPL, enqueue_edit, enqueue_resume, enqueue_task

app = FastAPI(title="DerivReport")


def _client_ip(request: Request | None) -> str:
    return (request.client.host if request and request.client else "") or ""


def _optional_principal(request: Request) -> Principal | None:
    """可选身份：下载类 GET 允许匿名，但带 token 时记录真实操作人。"""
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    try:
        return decode_token(auth.split(" ", 1)[1].strip())
    except Exception:
        return None


#: 负向测试包目录（默认不在提交下拉里展示）
REVERSE_DIR = "data/reverse"


def _bundle_folders(include_tests: bool) -> list[str]:
    """inbox 下的数据集优先（最新在前），reverse 仅在显式要求时追加。"""
    from deriv_report.datasets import list_datasets

    folders = [str(p) for p in list_datasets()]
    if include_tests:
        folders.append(REVERSE_DIR)
    return folders


@app.get("/api/bundles")
def list_bundles(include_tests: bool = False):
    """扫描数据集，供提交表单下拉选择；负向测试包需显式 ?include_tests=1。"""
    from deriv_report.datasets import derivative_bundle_path, latest_dataset

    items: list[dict] = []
    fallback = latest_dataset()
    for folder in _bundle_folders(include_tests):
        base = Path(folder)
        if not base.exists():
            continue
        derivs = sorted(base.glob("*derivative_bundle*.json"))
        cases = sorted(base.glob("*case_bundle*.json"))
        if folder.endswith("reverse"):
            cases = sorted(base.glob("RV-*.json"))
        for case in cases:
            if derivs:
                deriv = derivs[0]
            elif fallback is not None:
                deriv = derivative_bundle_path(fallback)
            else:
                continue
            kind = "reverse" if folder.endswith("reverse") else base.name
            items.append(
                {
                    "name": f"{base.name} / {case.name}",
                    "kind": kind,
                    "case_bundle_path": str(case).replace("\\", "/"),
                    "derivative_bundle_path": str(deriv).replace("\\", "/"),
                }
            )
    return {"bundles": items}


class LoginRequest(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
def login(req: LoginRequest):
    """用户名密码换 token（用户存 dr_users，bcrypt 哈希）。"""
    user = get_db()["dr_users"].find_one({"username": req.username, "active": True})
    if not user:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if not bcrypt.checkpw(req.password.encode(), user["password_hash"].encode()):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    principal = Principal(
        user_id=str(user["user_id"]), name=user.get("name") or req.username, role=user.get("role", "reviewer")
    )
    return {"token": create_token(principal), "principal": principal.as_dict()}


@app.get("/api/me")
def me(principal: Principal = Depends(require_role("reviewer", "auditor"))):
    return principal.as_dict()


@app.get("/")
def index(request: Request):
    """首页重定向；保留 query（如 ?task=…，编辑台跳回审核台用）。"""
    query = request.url.query
    target = "/static/index.html" + (f"?{query}" if query else "")
    return RedirectResponse(url=target)


class TaskCreateRequest(BaseModel):
    task_id: str
    case_bundle_path: str
    derivative_bundle_path: str
    report_type: str = "HEDGE_STRATEGY_EVAL"
    report_edition: str = "detailed"
    online_mode: bool = False
    mode: str = "live"
    priority: str = "normal"


def _normalized_edition(value: str | None) -> str:
    from deriv_report.report_spec import normalize_edition

    try:
        return normalize_edition(value or "detailed")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/tasks")
def create_task(
    req: TaskCreateRequest,
    request: Request,
    principal: Principal = Depends(require_role("reviewer")),
):
    allowed, quota_info = quotas.check_task_quota(principal.user_id)
    if not allowed:
        raise HTTPException(status_code=429, detail={"message": "当日任务配额已用尽", **quota_info})
    edition = _normalized_edition(req.report_edition)

    # 先落 QUEUED 记录，再入队：否则 worker 可能在记录创建前消费并更新状态（v9.2）
    get_db()["dr_tasks"].update_one(
        {"task_id": req.task_id},
        {
            "$setOnInsert": {
                "task_id": req.task_id,
                "status": "QUEUED",
                "outcome": None,
                "report_type": req.report_type,
                "report_edition": edition,
                "online_mode": bool(req.online_mode),
                "case_bundle_path": req.case_bundle_path,
                "derivative_bundle_path": req.derivative_bundle_path,
                "tenant": principal.user_id,
                "created_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )
    enqueue_task(
        {
            "task_id": req.task_id,
            "case_bundle_path": req.case_bundle_path,
            "derivative_bundle_path": req.derivative_bundle_path,
            "report_type": req.report_type,
            "report_edition": edition,
            "online_mode": bool(req.online_mode),
            "tenant": principal.user_id,
        },
        mode=req.mode,
        priority=req.priority,
    )
    audit.record(
        actor=principal.as_dict(),
        action="submit",
        task_id=req.task_id,
        reason=req.report_type,
        ip=_client_ip(request),
    )
    return {"task_id": req.task_id, "status": "QUEUED"}


@app.post("/api/tasks/{task_id}/retry")
def retry_task(
    task_id: str,
    request: Request,
    principal: Principal = Depends(require_role("reviewer")),
):
    """失败重试：用同样的 bundle 新建一个任务（v9-P4）。"""
    db = get_db()
    doc = db["dr_tasks"].find_one({"task_id": task_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    allowed, quota_info = quotas.check_task_quota(principal.user_id)
    if not allowed:
        raise HTTPException(status_code=429, detail={"message": "当日任务配额已用尽", **quota_info})

    new_id = f"{task_id}-r{datetime.now(timezone.utc).strftime('%H%M%S')}"
    db["dr_tasks"].update_one(
        {"task_id": new_id},
        {
            "$setOnInsert": {
                "task_id": new_id,
                "status": "QUEUED",
                "outcome": None,
                "report_type": doc.get("report_type") or "HEDGE_STRATEGY_EVAL",
                "report_edition": doc.get("report_edition") or "detailed",
                "online_mode": bool(doc.get("online_mode", False)),
                "case_bundle_path": doc.get("case_bundle_path") or "",
                "derivative_bundle_path": doc.get("derivative_bundle_path") or "",
                "tenant": principal.user_id,
                "created_at": datetime.now(timezone.utc),
                "retry_of": task_id,
            }
        },
        upsert=True,
    )
    enqueue_task(
        {
            "task_id": new_id,
            "case_bundle_path": doc.get("case_bundle_path") or "",
            "derivative_bundle_path": doc.get("derivative_bundle_path") or "",
            "report_type": doc.get("report_type") or "HEDGE_STRATEGY_EVAL",
            "report_edition": doc.get("report_edition") or "detailed",
            "online_mode": bool(doc.get("online_mode", False)),
            "tenant": principal.user_id,
        },
        mode="live",
    )
    audit.record(
        actor=principal.as_dict(),
        action="retry",
        task_id=new_id,
        reason=f"retry_of={task_id}",
        ip=_client_ip(request),
    )
    return {"task_id": new_id, "status": "QUEUED", "retry_of": task_id}


@app.get("/api/tasks")
def list_tasks():
    db = get_db()
    docs = list(
        db["dr_tasks"]
        .find(
            {},
            {
                "task_id": 1,
                "status": 1,
                "outcome": 1,
                "report_type": 1,
                "report_edition": 1,
                "created_at": 1,
                "report_version": 1,
                "edit_round": 1,
                "_id": 0,
            },
        )
        .sort("created_at", -1)
        .limit(100)
    )
    return {"tasks": docs}


def _worker_alive(db, now: datetime, window: int = 120) -> bool:
    """最近 window 秒内是否有 worker 指标（v9-P3.5）。"""
    latest = db["dr_worker_metrics"].find_one(sort=[("at", -1)])
    if not latest or not latest.get("at"):
        return False
    at = latest["at"]
    if getattr(at, "tzinfo", None) is None:
        at = at.replace(tzinfo=timezone.utc)
    return (now - at).total_seconds() < window


@app.get("/api/tasks/{task_id}/progress")
def get_progress(task_id: str):
    """任务进度（v9-P3.5）：阶段 / 节点 / 百分比 / worker 存活 / 阻断数。"""
    db = get_db()
    task = db["dr_tasks"].find_one({"task_id": task_id})
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    now = datetime.now(timezone.utc)
    worker_alive = _worker_alive(db, now)

    queue_lag = None
    try:
        for group in get_stream_client().xinfo_groups(STREAM_TMPL.format(mode="live")):
            if group.get("name") == GROUP_TMPL.format(mode="live"):
                queue_lag = group.get("lag")
                break
    except Exception:
        queue_lag = None

    blocking = 0
    snap = db["dr_verifications"].find_one(
        {"task_id": task_id}, {"guard.blocking": 1}, sort=[("created_at", -1)]
    )
    if snap:
        blocking = int(((snap.get("guard") or {}).get("blocking")) or 0)

    return {
        "task_id": task_id,
        **compute_progress(
            task,
            now=now,
            worker_alive=worker_alive,
            queue_lag=queue_lag,
            blocking=blocking,
        ),
    }


@app.get("/api/tasks/{task_id}")
def get_task(task_id: str):
    db = get_db()
    doc = db["dr_tasks"].find_one({"task_id": task_id}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="任务不存在或未完成")
    doc.setdefault("report_edition", "detailed")
    return doc


@app.get("/api/tasks/{task_id}/report", response_class=HTMLResponse)
def get_report(task_id: str):
    """报告 HTML 预览：优先按当前 Document Model 现渲染（与 PDF 同源）。"""
    db = get_db()
    doc = db["dr_reports"].find_one({"task_id": task_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="报告不存在")

    task = db["dr_tasks"].find_one({"task_id": task_id}) or {}
    raw_doc = task.get("doc_model")
    refs = task.get("input_refs") or {
        "case_bundle_path": task.get("case_bundle_path"),
        "derivative_bundle_path": task.get("derivative_bundle_path"),
    }
    if raw_doc and refs.get("case_bundle_path") and refs.get("derivative_bundle_path"):
        try:
            from deriv_report.adapters.upstream_v3 import build_logical_view
            from deriv_report.contracts.doc_model import DocModel
            from deriv_report.render.html import render_report_html
            from deriv_report.render.typst import build_data

            view = build_logical_view(
                json.loads(Path(refs["case_bundle_path"]).read_text(encoding="utf-8")),
                json.loads(Path(refs["derivative_bundle_path"]).read_text(encoding="utf-8")),
            )
            model = DocModel.model_validate(raw_doc)
            data = build_data(
                view, report_date=model.report_date, task_id=task_id
            )
            return HTMLResponse(render_report_html(view, model, data, task_id))
        except Exception:
            pass  # 回退到归档 HTML

    return HTMLResponse(doc.get("html", "<p>无报告</p>"))


@app.post("/api/tasks/{task_id}/review")
def review_task(
    task_id: str,
    decision: str,
    request: Request,
    note: str = "",
    force: bool = False,
    reason: str = "",
    payload: dict | None = Body(None),
    principal: Principal = Depends(require_role("reviewer")),
):
    """人工审核：approve → 出正式版；reject（带 feedback/targets）→ 重新生成。

    B 方案：发布态存在 BLOCKING 发现时，approve 会被 409 拦下；
    必须显式 `force=true&reason=...` 才算"知情放行"，放行记录写入核查空间。

    身份：审核人**只从 token 取**，请求体里的 `reviewer` 一律忽略。
    """
    if decision not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="decision 必须为 approve/reject")
    body = payload or {}
    feedback = str(body.get("feedback") or note or "")
    targets = [str(t) for t in (body.get("targets") or [])]
    reviewer = principal.name or principal.user_id

    if decision == "approve" and not force:
        snapshot = load_snapshot(task_id)
        blocking = [
            f
            for f in ((snapshot or {}).get("guard") or {}).get("findings", [])
            if f.get("level") == "BLOCKING"
        ]
        if blocking:
            raise HTTPException(
                status_code=409,
                detail={
                    "blocked": True,
                    "message": "存在阻断项，需知情放行（force=true&reason=…）",
                    "findings": blocking,
                },
            )

    db = get_db()
    # 审核历史：每轮追加一条（不覆盖），round 为该任务的第几轮审核
    round_no = db["dr_reviews"].count_documents({"task_id": task_id}) + 1
    current_version = (load_snapshot(task_id) or {}).get("report_version") or "1.0.0"
    db["dr_reviews"].insert_one(
        {
            "task_id": task_id,
            "round": round_no,
            "report_version": current_version,
            "decision": decision,
            "note": feedback,
            "targets": targets,
            "reviewer": reviewer,
            "force_release": bool(force),
            "release_reason": reason if force else "",
            "created_at": datetime.now(timezone.utc),
        }
    )
    # 投递 resume 消息：approve→N8 出正式件；reject→N2 带 feedback/targets 重新生成
    enqueue_resume(
        task_id, decision, feedback, targets, reviewer=reviewer, force=force, reason=reason
    )
    feedback_store.record(
        task_id,
        "force_release" if (force and decision == "approve") else decision,
        version=current_version,
        reviewer=reviewer,
        feedback=feedback or reason,
        targets=targets,
        claim_ids=[str(c) for c in (body.get("claim_ids") or [])],
    )
    audit.record(
        actor=principal.as_dict(),
        action="force_release" if (force and decision == "approve") else decision,
        task_id=task_id,
        reason=reason if force else feedback,
        target_digest=str((load_snapshot(task_id) or {}).get("hashes", {}).get("content_sha256", "")),
        ip=_client_ip(request),
    )
    return {
        "task_id": task_id,
        "round": round_no,
        "decision": decision,
        "feedback": feedback,
        "targets": targets,
        "reviewer": reviewer,
        "force_release": bool(force),
        "status": "RESUME_ENQUEUED",
    }


@app.post("/api/tasks/{task_id}/revoke")
def revoke_task(
    task_id: str,
    request: Request,
    reason: str = "",
    principal: Principal = Depends(require_role("reviewer")),
):
    """签批后 24 小时内撤销：报告置 VOID，任务退回可编辑草稿。"""
    reviewer = principal.name or principal.user_id
    db = get_db()
    doc = db["dr_tasks"].find_one({"task_id": task_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if doc.get("status") != "FINAL":
        raise HTTPException(status_code=409, detail=f"仅已签批任务可撤销（当前 {doc.get('status')}）")

    signed_raw = doc.get("signed_at") or doc.get("finalized_at")
    try:
        signed_at = datetime.fromisoformat(str(signed_raw))
    except (TypeError, ValueError):
        signed_at = datetime.now(timezone.utc)
    if signed_at.tzinfo is None:
        signed_at = signed_at.replace(tzinfo=timezone.utc)

    elapsed = datetime.now(timezone.utc) - signed_at
    if elapsed.total_seconds() > 24 * 3600:
        raise HTTPException(status_code=409, detail="已超过 24 小时撤销窗口，只能出新版本")

    revoked_at = datetime.now(timezone.utc)
    db["dr_tasks"].update_one(
        {"task_id": task_id},
        {
            "$set": {
                "status": "REVOKED",
                "revoked_at": revoked_at,
                "revoke_reason": reason,
                "revoke_reviewer": reviewer,
                "revoked_report_hash": doc.get("report_hash"),
            }
        },
    )
    round_no = db["dr_reviews"].count_documents({"task_id": task_id}) + 1
    db["dr_reviews"].insert_one(
        {
            "task_id": task_id,
            "round": round_no,
            "decision": "revoke",
            "note": reason,
            "reviewer": reviewer,
            "target_hash": doc.get("report_hash"),
            "created_at": revoked_at,
        }
    )
    audit.record(
        actor=principal.as_dict(),
        action="revoke",
        task_id=task_id,
        reason=reason,
        target_digest=str(doc.get("report_hash") or ""),
        ip=_client_ip(request),
    )
    return {
        "task_id": task_id,
        "status": "REVOKED",
        "reason": reason,
        "note": "已外发副本无法回收，请在制度侧同步作废",
    }


@app.get("/api/tasks/{task_id}/audit-log")
def get_audit_log(
    task_id: str,
    principal: Principal = Depends(require_role("reviewer", "auditor")),
):
    """审计日志：谁、何时、对哪个版本、做了什么。"""
    return {"task_id": task_id, "logs": audit.list_logs(task_id)}


@app.get("/api/tasks/{task_id}/feedback")
def get_feedback(
    task_id: str,
    principal: Principal = Depends(require_role("reviewer", "auditor")),
):
    """审核反馈沉淀（用于 prompt 迭代与评测集构建）。"""
    return {"task_id": task_id, "feedback": feedback_store.list_feedback(task_id)}


@app.post("/api/tasks/{task_id}/versions")
def create_version(
    task_id: str,
    request: Request,
    principal: Principal = Depends(require_role("reviewer")),
):
    """出新版本：克隆输入，按新版本号创建任务并重新生成草稿。

    用于"撤销超 24h"或已发布后需要修订的场景；LLM 结果命中缓存，生成很快。
    """
    from deriv_report.publish.versioning import next_version as _next_version
    from deriv_report.store.reports import list_versions as _published_versions

    db = get_db()
    task = db["dr_tasks"].find_one({"task_id": task_id})
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task.get("status") not in ("FINAL", "REVOKED"):
        raise HTTPException(
            status_code=409,
            detail=f"仅已发布/已撤销任务可出新版本（当前 {task.get('status')}）",
        )

    version = _next_version(_published_versions(task_id), content_changed=True)
    new_task_id = f"{task_id}-v{version}"
    enqueue_task(
        {
            "task_id": new_task_id,
            "case_bundle_path": task.get("case_bundle_path"),
            "derivative_bundle_path": task.get("derivative_bundle_path"),
            "report_type": task.get("report_type") or "HEDGE_STRATEGY_EVAL",
            "report_edition": task.get("report_edition") or "detailed",
        }
    )
    db["dr_tasks"].update_one(
        {"task_id": new_task_id},
        {
            "$set": {
                "task_id": new_task_id,
                "parent_task_id": task_id,
                "report_version": version,
                "case_bundle_path": task.get("case_bundle_path"),
                "derivative_bundle_path": task.get("derivative_bundle_path"),
                "report_type": task.get("report_type") or "HEDGE_STRATEGY_EVAL",
                "report_edition": task.get("report_edition") or "detailed",
                "status": "QUEUED",
            }
        },
        upsert=True,
    )
    audit.record(
        actor=principal.as_dict(),
        action="new_version",
        task_id=task_id,
        version=version,
        reason=f"new_task={new_task_id}",
        ip=_client_ip(request),
    )
    return {
        "parent_task_id": task_id,
        "task_id": new_task_id,
        "report_version": version,
        "status": "QUEUED",
    }


@app.get("/api/tasks/{task_id}/reviews")
def list_reviews(task_id: str):
    """审核历史（按轮次升序）。"""
    db = get_db()
    docs = list(
        db["dr_reviews"].find({"task_id": task_id}, {"_id": 0}).sort("round", 1)
    )
    return {"task_id": task_id, "reviews": docs}


@app.get("/api/tasks/{task_id}/pdf")
def get_pdf(task_id: str, request: Request):
    """下载正式版 PDF（需先签字通过）；下载动作写审计（v9-P4）。"""
    db = get_db()
    doc = db["dr_tasks"].find_one({"task_id": task_id})
    if not doc:
        raise HTTPException(status_code=404, detail="任务不存在")
    pdf = (doc.get("output_paths") or {}).get("pdf")
    if not pdf:
        raise HTTPException(status_code=404, detail="PDF 不存在（需先签字通过）")
    path = Path(pdf)
    if not path.exists():
        raise HTTPException(status_code=404, detail="PDF 文件缺失")
    principal = _optional_principal(request)
    audit.record(
        actor=(principal.as_dict() if principal else {"name": "anonymous", "role": ""}),
        action="download_final",
        task_id=task_id,
        version=doc.get("report_version") or "",
        target_digest=(doc.get("signature") or {}).get("pdf_sha256") or "",
        ip=_client_ip(request),
    )
    return FileResponse(str(path), media_type="application/pdf", filename=f"{task_id}.pdf")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/metrics", response_class=PlainTextResponse)
def metrics():
    """Prometheus 文本指标：任务状态、token/成本、队列积压。"""
    db = get_db()
    lines: list[str] = []

    lines.append("# HELP derivreport_tasks_total 任务数（按状态）")
    lines.append("# TYPE derivreport_tasks_total gauge")
    for row in db["dr_tasks"].aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}]):
        status = row.get("_id") or "UNKNOWN"
        lines.append(f'derivreport_tasks_total{{status="{status}"}} {row.get("n", 0)}')

    tokens = list(
        db["dr_llm_calls"].aggregate(
            [
                {
                    "$group": {
                        "_id": None,
                        "input": {"$sum": "$input_tokens"},
                        "output": {"$sum": "$output_tokens"},
                        "calls": {"$sum": 1},
                    }
                }
            ]
        )
    )
    total_in = tokens[0]["input"] if tokens else 0
    total_out = tokens[0]["output"] if tokens else 0
    calls = tokens[0]["calls"] if tokens else 0
    lines.append("# HELP derivreport_llm_tokens_total LLM token 总量")
    lines.append("# TYPE derivreport_llm_tokens_total counter")
    lines.append(f'derivreport_llm_tokens_total{{direction="input"}} {total_in}')
    lines.append(f'derivreport_llm_tokens_total{{direction="output"}} {total_out}')
    lines.append("# HELP derivreport_llm_calls_total LLM 调用次数")
    lines.append("# TYPE derivreport_llm_calls_total counter")
    lines.append(f"derivreport_llm_calls_total {calls}")

    from deriv_report.store.llm_calls import estimate_cost

    lines.append("# HELP derivreport_llm_cost_yuan 估算成本（元）")
    lines.append("# TYPE derivreport_llm_cost_yuan gauge")
    lines.append(f"derivreport_llm_cost_yuan {estimate_cost(total_in, total_out)}")

    try:
        pending = get_stream_client().xlen("dr:queue:reports:live")
    except Exception:
        pending = 0
    lines.append("# HELP derivreport_queue_length 任务流长度（近似积压）")
    lines.append("# TYPE derivreport_queue_length gauge")
    lines.append(f"derivreport_queue_length {pending}")

    lines.append("# HELP derivreport_verifications_total 核查快照数")
    lines.append("# TYPE derivreport_verifications_total gauge")
    lines.append(f"derivreport_verifications_total {db['dr_verifications'].estimated_document_count()}")

    latest = db["dr_worker_metrics"].find_one(sort=[("at", -1)])
    lines.append("# HELP derivreport_worker_pending worker 待处理消息数")
    lines.append("# TYPE derivreport_worker_pending gauge")
    lines.append(
        f'derivreport_worker_pending{{queue="high"}} {(latest or {}).get("pending_high", 0)}'
    )
    lines.append(
        f'derivreport_worker_pending{{queue="normal"}} {(latest or {}).get("pending_normal", 0)}'
    )
    try:
        conflicts = int(get_stream_client().get("dr:stat:lease_conflicts") or 0)
    except Exception:
        conflicts = int((latest or {}).get("lease_conflicts", 0) or 0)
    lines.append("# HELP derivreport_lease_conflicts_total 租约冲突次数")
    lines.append("# TYPE derivreport_lease_conflicts_total counter")
    lines.append(f"derivreport_lease_conflicts_total {conflicts}")

    return "\n".join(lines) + "\n"


def _html_to_text(html: str) -> str:
    """HTML → 纯文本行（供版本 diff）。"""
    import html as html_mod
    import re

    text = re.sub(r"<style.*?</style>", "", html or "", flags=re.S)
    text = re.sub(r"<script.*?</script>", "", text, flags=re.S)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_mod.unescape(text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


@app.get("/api/tasks/{task_id}/versions")
def list_versions(task_id: str):
    """报告版本列表（不含 HTML）。"""
    db = get_db()
    docs = list(
        db["dr_report_versions"]
        .find({"task_id": task_id}, {"_id": 0, "html": 0})
        .sort("version", 1)
    )
    return {"task_id": task_id, "versions": docs}


@app.get("/api/tasks/{task_id}/diff")
def diff_versions(task_id: str, a: int, b: int):
    """两版报告的纯文本 unified diff。"""
    import difflib

    db = get_db()
    va = db["dr_report_versions"].find_one({"task_id": task_id, "version": a})
    vb = db["dr_report_versions"].find_one({"task_id": task_id, "version": b})
    if not va or not vb:
        raise HTTPException(status_code=404, detail="版本不存在")
    ta = _html_to_text(va.get("html", ""))
    tb = _html_to_text(vb.get("html", ""))
    lines = list(
        difflib.unified_diff(
            ta.splitlines(), tb.splitlines(), fromfile=f"v{a}", tofile=f"v{b}", lineterm=""
        )
    )
    return {"task_id": task_id, "from": a, "to": b, "diff": lines}


@app.get("/api/chapters")
def chapters(edition: str = "detailed"):
    """章清单（详细版 12 章；精炼版 8 章，前端驳回时选重生成范围用）。"""
    from deriv_report.report_spec import chapter_titles_for, normalize_edition

    try:
        titles = chapter_titles_for(normalize_edition(edition))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"chapters": [{"id": k, "title": v} for k, v in titles.items()]}


@app.get("/api/report-spec")
def report_spec_endpoint(edition: str = "detailed"):
    """完整章节结构（编辑器渲染二三级标题/目录用，v9.1-D）。"""
    from deriv_report.report_spec import edition_index, normalize_edition

    try:
        index = edition_index(normalize_edition(edition))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    chapters_payload = []
    for chapter in index["spec"]:
        num = index["seq"][chapter.chapter_id]
        sections = []
        for section in chapter.sections:
            seq = section.key.split(".")[-1]
            section_id = f"{chapter.chapter_id}.{seq}"
            subs = []
            for sub in section.subs:
                sub_seq = sub.key.split(".")[-1]
                subs.append(
                    {
                        "id": f"{section_id}.{sub_seq}",
                        "label": f"{num}.{seq}.{sub_seq}",
                        "title": sub.title,
                    }
                )
            sections.append(
                {
                    "id": section_id,
                    "label": f"{num}.{seq}",
                    "title": section.title,
                    "subs": subs,
                }
            )
        chapters_payload.append(
            {
                "id": chapter.chapter_id,
                "label": f"第{num}章",
                "title": chapter.title,
                "sections": sections,
            }
        )
    return {"chapters": chapters_payload}


# ---------------------------------------------------------------------------
# 编辑台接口（P4）
# ---------------------------------------------------------------------------


class DraftSubmit(BaseModel):
    owner: str
    base_revision: str = ""
    blocks: list[dict] | None = None


class AutosaveRequest(BaseModel):
    blocks: list[dict]
    revision: str = ""


class PreviewRequest(BaseModel):
    blocks: list[dict] | None = None


@app.put("/api/tasks/{task_id}/draft/autosave")
def autosave_draft(
    task_id: str,
    req: AutosaveRequest,
    principal: Principal = Depends(require_role("reviewer")),
):
    """自动保存：只写快照（供撤回），**不跑图、不排版、不生成 PDF**。"""
    from deriv_report.graph.nodes.n7b_apply_edit import revision_of_payload

    owner = principal.name or principal.user_id
    task = get_db()["dr_tasks"].find_one({"task_id": task_id}, {"status": 1})
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    try:
        locks.ensure_owner(get_stream_client(), task_id, owner)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    revision = revision_of_payload({"blocks": req.blocks})
    save_snapshot(task_id, revision, req.blocks, actor=owner)
    now = datetime.now(timezone.utc)
    get_db()["dr_tasks"].update_one(
        {"task_id": task_id},
        {"$set": {"autosave_revision": revision, "autosave_at": now}},
    )
    return {"task_id": task_id, "autosave_revision": revision, "at": now.isoformat()}


@app.get("/api/tasks/{task_id}/draft/history")
def draft_history(
    task_id: str,
    principal: Principal = Depends(require_role("reviewer", "auditor")),
):
    return {"task_id": task_id, "snapshots": list_snapshots(task_id, limit=50)}


@app.get("/api/tasks/{task_id}/draft/history/{revision}")
def draft_history_item(
    task_id: str,
    revision: str,
    principal: Principal = Depends(require_role("reviewer", "auditor")),
):
    snap = get_snapshot(task_id, revision)
    if snap is None:
        raise HTTPException(status_code=404, detail="快照不存在")
    return snap


@app.post("/api/tasks/{task_id}/draft/preview")
def preview_draft(
    task_id: str,
    principal: Principal = Depends(require_role("reviewer")),
):
    """同步排版"已保存的 doc_model"（v9.1-A）。

    预览前必须先保存；这里只渲染服务端已保存版本，不再接受未保存 blocks，
    从根上保证"左编辑区 = 右预览 = 可下载版本"。
    """
    from deriv_report.render.preview import render_preview

    db = get_db()
    task = db["dr_tasks"].find_one({"task_id": task_id})
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if not task.get("doc_model"):
        raise HTTPException(status_code=409, detail="尚无文档模型，无法预览")

    result = render_preview(task)
    if not result["ok"]:
        db["dr_tasks"].update_one(
            {"task_id": task_id}, {"$set": {"preview_error": result["error"]}}
        )
        raise HTTPException(status_code=422, detail=f"排版失败：{result['error']}")

    now = datetime.now(timezone.utc)
    # 预览永远渲染"已保存的 doc_model"，因此其版本就是 edit_revision；
    # 不能再用 doc_model 重算哈希（历史任务的哈希语义可能不同，会误判过期）。
    revision = task.get("edit_revision") or result["revision"]
    db["dr_tasks"].update_one(
        {"task_id": task_id},
        {
            "$set": {
                "preview_pdf": result["pdf"],
                "preview_revision": revision,
                "preview_at": now,
                "preview_error": None,
            }
        },
    )
    return {
        "task_id": task_id,
        "status": "READY",
        "edit_revision": task.get("edit_revision", ""),
        "preview_revision": revision,
        "preview_at": now.isoformat(),
        "pdf_url": f"/api/tasks/{task_id}/draft-pdf",
    }


@app.get("/api/tasks/{task_id}/draft")
def get_draft(task_id: str):
    """返回文档模型 + 版本 + 锁状态，供编辑台加载。"""
    db = get_db()
    doc = db["dr_tasks"].find_one({"task_id": task_id}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="任务不存在或未完成")

    owner = locks.owner_of(get_stream_client(), task_id)
    return {
        "task_id": task_id,
        "status": doc.get("status"),
        "revision": doc.get("edit_revision", ""),
        "edit_round": doc.get("edit_round", 0),
        "doc_model": doc.get("doc_model"),
        "page_map": doc.get("page_map", {}),
        "lock_owner": owner,
        "editable": bool(owner),
        "output_paths": doc.get("output_paths", {}),
        # v9-P1：保存 / 预览 / 自动保存 三个版本号
        "preview_revision": doc.get("preview_revision", ""),
        "preview_at": doc.get("preview_at"),
        "autosave_revision": doc.get("autosave_revision", ""),
        "autosave_at": doc.get("autosave_at"),
        "report_version": doc.get("report_version", ""),
    }


@app.put("/api/tasks/{task_id}/draft")
def put_draft(
    task_id: str,
    req: DraftSubmit,
    request: Request,
    principal: Principal = Depends(require_role("reviewer")),
):
    """提交编辑：校验锁归属后入队（异步执行守卫 + 重排）。

    锁归属以 token 身份为准，`owner` 字段不再可信。
    """
    owner = principal.name or principal.user_id
    r = get_stream_client()
    try:
        locks.ensure_owner(r, task_id, owner)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    enqueue_edit(task_id, owner, req.blocks, req.base_revision)
    audit.record(
        actor=principal.as_dict(),
        action="edit_submit",
        task_id=task_id,
        reason=f"blocks={len(req.blocks or [])}",
        ip=_client_ip(request),
    )
    return {
        "task_id": task_id,
        "status": "EDIT_QUEUED",
        "base_revision": req.base_revision,
        "blocks": len(req.blocks or []),
    }


@app.get("/api/tasks/{task_id}/edit-report")
def get_edit_report(task_id: str):
    """最近一次守卫结果（E01–E14）。"""
    db = get_db()
    doc = db["dr_tasks"].find_one({"task_id": task_id}, {"edit_report": 1, "_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"task_id": task_id, "edit_report": doc.get("edit_report")}


@app.post("/api/tasks/{task_id}/lock")
def acquire_lock(
    task_id: str,
    ttl_ms: int = locks.DEFAULT_TTL_MS,
    principal: Principal = Depends(require_role("reviewer")),
):
    """申请/续期编辑锁（心跳由前端定时调用）。持有者 = token 身份。"""
    owner = principal.name or principal.user_id
    r = get_stream_client()
    if locks.acquire(r, task_id, owner, ttl_ms):
        return {"task_id": task_id, "owner": owner, "ttl_ms": locks.ttl_ms(r, task_id)}
    current = locks.owner_of(r, task_id)
    raise HTTPException(status_code=409, detail=f"任务正被 {current} 编辑")


@app.delete("/api/tasks/{task_id}/lock")
def release_lock(
    task_id: str,
    principal: Principal = Depends(require_role("reviewer")),
):
    """释放编辑锁（仅持有者可释放）。"""
    owner = principal.name or principal.user_id
    r = get_stream_client()
    released = locks.release(r, task_id, owner)
    return {"task_id": task_id, "released": released}


@app.get("/api/tasks/{task_id}/preview", response_class=HTMLResponse)
def get_preview(task_id: str):
    """编辑视图（近似排版，可内嵌）。"""
    db = get_db()
    doc = db["dr_tasks"].find_one({"task_id": task_id}, {"output_paths": 1, "_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    path = (doc.get("output_paths") or {}).get("edit_view")
    if not path or not Path(path).exists():
        raise HTTPException(status_code=404, detail="编辑视图尚未生成")
    return HTMLResponse(Path(path).read_text(encoding="utf-8"))


@app.get("/api/tasks/{task_id}/catalog")
def get_catalog(task_id: str):
    """可插入的数值目录 + 图表引用目录（供编辑器的插入器使用）。"""
    db = get_db()
    doc = db["dr_tasks"].find_one({"task_id": task_id}, {"output_paths": 1, "doc_model": 1, "_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    values: list[dict] = []
    data_path = (doc.get("output_paths") or {}).get("data")
    if data_path and Path(data_path).exists():
        try:
            data = json.loads(Path(data_path).read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = {}

        def push(ns: str, ref: str, field: str, entry, group: str) -> None:
            if isinstance(entry, dict):
                label = entry.get("display") or entry.get("display_num") or ""
            else:
                label = str(entry or "")
            if label:
                values.append(
                    {"ns": ns, "ref": ref, "field": field, "label": label, "group": group}
                )

        for run_id, fields in (data.get("model") or {}).items():
            for field, entry in fields.items():
                push("mr", run_id, field, entry, run_id)
        for fid, entry in (data.get("facts") or {}).items():
            push("fact", fid, "", entry, "企业事实")
        for cid, fields in (data.get("case") or {}).items():
            for field, entry in fields.items():
                push("case", cid, field, entry, cid)
        for sid, fields in (data.get("snap") or {}).items():
            for field, entry in fields.items():
                push("snap", sid, field, entry, sid)
        for eid, fields in (data.get("ctx") or {}).items():
            for field, entry in fields.items():
                push("ctx", eid, field, entry, eid)

    refs = [
        {"kind": kind, "target": target, "label": label}
        for key, label in (doc.get("doc_model", {}).get("numbering") or {}).items()
        for kind, target in [key.split(":", 1)]
    ]
    return {"task_id": task_id, "values": values, "refs": refs}


@app.get("/api/tasks/{task_id}/draft-pdf")
def get_draft_pdf(task_id: str, request: Request, download: bool = False):
    """草稿 PDF。

    - 默认 **inline**（编辑台预览，不触发下载）；
    - `?download=1` 才附件下载，且要求 **预览版本 == 当前已保存版本**（v9-P1）。
    """
    db = get_db()
    doc = db["dr_tasks"].find_one(
        {
            "task_id": task_id,
        },
        {
            "output_paths": 1,
            "preview_pdf": 1,
            "preview_revision": 1,
            "edit_revision": 1,
            "_id": 0,
        },
    )
    if doc is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    if download:
        preview_rev = doc.get("preview_revision") or ""
        edit_rev = doc.get("edit_revision") or ""
        if not preview_rev:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "尚未生成印刷预览，请先保存并点击「印刷预览」",
                    "edit_revision": edit_rev,
                    "preview_revision": "",
                },
            )
        if preview_rev != edit_rev:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "预览落后于最新保存版本，请重新预览后再下载",
                    "edit_revision": edit_rev,
                    "preview_revision": preview_rev,
                },
            )

    path = doc.get("preview_pdf") or (doc.get("output_paths") or {}).get("draft_pdf")
    if not path or not Path(path).exists():
        raise HTTPException(status_code=404, detail="草稿 PDF 尚未生成")
    if download:
        headers = {"Content-Disposition": f'attachment; filename="{task_id}-draft.pdf"'}
        principal = _optional_principal(request)
        audit.record(
            actor=(principal.as_dict() if principal else {"name": "anonymous", "role": ""}),
            action="download_draft",
            task_id=task_id,
            version=doc.get("preview_revision") or "",
            ip=_client_ip(request),
        )
    else:
        headers = {"Content-Disposition": "inline"}
    return FileResponse(path, media_type="application/pdf", headers=headers)


@app.get("/api/tasks/{task_id}/assets/{name}")
def get_asset(task_id: str, name: str):
    """表格/图表资源（编辑视图里的 SVG）。"""
    if "/" in name or "\\" in name or name.startswith("."):
        raise HTTPException(status_code=400, detail="非法资源名")
    db = get_db()
    doc = db["dr_tasks"].find_one({"task_id": task_id}, {"output_paths": 1, "_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    workdir = (doc.get("output_paths") or {}).get("workdir")
    if not workdir:
        raise HTTPException(status_code=404, detail="资源目录缺失")
    path = Path(workdir) / "assets" / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="资源不存在")
    media = "image/svg+xml" if path.suffix == ".svg" else "application/octet-stream"
    return FileResponse(str(path), media_type=media)


@app.get("/api/tasks/{task_id}/verification")
def get_verification(task_id: str, stage: str | None = None, version: str | None = None):
    """核查空间快照（E01–E14 / 锚点 / 辩论 / 溯源 / 哈希 / 签批）。

    这些内容**不进报告**，只在核查中心展示并可导出交接包。
    `version` 缺省取最新版本。
    """
    if stage not in (None, "draft", "final"):
        raise HTTPException(status_code=400, detail="stage 只能是 draft / final")
    snapshot = load_snapshot(task_id, stage, version)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="核查记录尚未生成")
    return snapshot


@app.get("/api/tasks/{task_id}/audit-package")
def get_audit_package(task_id: str, version: str | None = None):
    """交接包（签名 JSON）：给下游基座做套保会计审计。"""
    package = load_package(task_id, version)
    if package is None:
        raise HTTPException(status_code=404, detail="交接包尚未生成（需先发布正式件）")
    return package


@app.get("/api/tasks/{task_id}/audit-package/download")
def download_audit_package(task_id: str):
    doc = get_db()["dr_tasks"].find_one({"task_id": task_id}, {"output_paths": 1, "_id": 0})
    path = ((doc or {}).get("output_paths") or {}).get("audit_package")
    if not path or not Path(path).exists():
        raise HTTPException(status_code=404, detail="交接包文件不存在")
    return FileResponse(str(path), media_type="application/json", filename=f"{task_id}-audit-package.json")


@app.get("/api/tasks/{task_id}/verify-sheet.pdf")
def get_verify_sheet(task_id: str):
    """一页核查单（归档用，不进入报告）。"""
    doc = get_db()["dr_tasks"].find_one({"task_id": task_id}, {"output_paths": 1, "_id": 0})
    path = ((doc or {}).get("output_paths") or {}).get("verify_sheet")
    if not path or not Path(path).exists():
        raise HTTPException(status_code=404, detail="核查单尚未生成")
    return FileResponse(str(path), media_type="application/pdf", filename=f"{task_id}-verify-sheet.pdf")


@app.get("/verify/{task_id}", response_class=HTMLResponse)
def verify_page(task_id: str):
    """核查中心页面（构建产物：api/static/verify.html）。"""
    page = _STATIC / "verify.html"
    if not page.exists():
        raise HTTPException(status_code=404, detail="核查中心尚未构建（frontend 执行 npm run build）")
    return HTMLResponse(page.read_text(encoding="utf-8"))


@app.get("/login", response_class=HTMLResponse)
def login_page():
    """登录页（构建产物：api/static/login.html）。"""
    page = _STATIC / "login.html"
    if not page.exists():
        raise HTTPException(status_code=404, detail="登录页尚未构建（frontend 执行 npm run build）")
    return HTMLResponse(page.read_text(encoding="utf-8"))


@app.get("/editor/{task_id}", response_class=HTMLResponse)
def editor_page(task_id: str):
    """编辑台页面（构建产物，由 Vite 输出到 api/static/editor.html）。"""
    page = _STATIC / "editor.html"
    if not page.exists():
        raise HTTPException(status_code=404, detail="编辑台尚未构建（frontend 执行 npm run build）")
    return HTMLResponse(page.read_text(encoding="utf-8"))


# 前端静态页（审核台）
_STATIC = Path(os.environ.get("DR_STATIC_ROOT") or Path(__file__).resolve().parent / "static")
if _STATIC.exists():
    app.mount("/static", StaticFiles(directory=str(_STATIC)), name="static")
