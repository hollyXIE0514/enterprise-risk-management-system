"""worker/main.py：Redis Streams 消费者 + LangGraph 执行器（M2/M4）。

消费者组按模式隔离（cg:live / cg:demo）；租约 SET NX PX；
两阶段：submit 消息跑 N0→N6 出草稿（挂起）；resume 消息按审核决定恢复（approve→N7 / reject→N5）。
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.config import settings
from deriv_report.contracts.doc_model import DocModel
from deriv_report.graph.nodes.n7b_apply_edit import revision_of_payload
from deriv_report.render.typst import render_report
from deriv_report.rules.bundle import seal_bundle
from deriv_report.store.mongo import get_client, get_db
from deriv_report.store.redis import get_checkpointer, get_stream_client

from . import edit_flow
from .runner import resume_report, run_report

LEASE_TTL_MS = 300_000  # 5 分钟租约
XCLAIM_MIN_IDLE_MS = 120_000
WORKER_ID = f"worker-{uuid.uuid4().hex[:8]}"

STREAM_TMPL = "dr:queue:reports:{mode}"
GROUP_TMPL = "cg:{mode}"
# worker 处理租约：与「人工编辑锁」分区，避免人和 worker 互抢同一 key
LEASE_TMPL = "dr:lease:task:{task_id}"
#: 高优先级队列（v8-G）：审批后的 resume 走 high，先生成后审批的 submit 走 normal
HIGH_STREAM_TMPL = "dr:queue:reports:{mode}:high"
CONFLICT_KEY = "dr:stat:lease_conflicts"


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def enqueue_task(
    task: dict, mode: str = "live", redis_url: str = settings.REDIS_URL, priority: str = "normal"
) -> str:
    """API 侧入队：提交任务（type=submit）。"""
    r = get_stream_client(redis_url)
    payload = {k: str(v) for k, v in task.items()}
    payload["type"] = "submit"
    template = HIGH_STREAM_TMPL if priority == "high" else STREAM_TMPL
    return r.xadd(template.format(mode=mode), payload)


def enqueue_resume(
    task_id: str,
    decision: str,
    feedback: str = "",
    targets: list[str] | None = None,
    mode: str = "live",
    redis_url: str = settings.REDIS_URL,
    reviewer: str = "",
    force: bool = False,
    reason: str = "",
) -> str:
    """API 侧入队：审核决定（reject 带 feedback/targets 驱动重新生成）。"""
    r = get_stream_client(redis_url)
    return r.xadd(
        HIGH_STREAM_TMPL.format(mode=mode),
        {
            "type": "resume",
            "task_id": task_id,
            "decision": decision,
            "feedback": feedback,
            "targets": ",".join(targets or []),
            "reviewer": reviewer,
            "force": "1" if force else "",
            "reason": reason,
        },
    )


def enqueue_preview(
    task_id: str,
    mode: str = "live",
    redis_url: str = settings.REDIS_URL,
    snapshot_revision: str = "",
) -> str:
    """按需排版：把"当前文档模型"渲染成预览 PDF（不改变已保存版本）。

    `snapshot_revision` 非空时，worker 会先取该自动保存快照的 blocks 应用后再排版，
    从而支持"预览尚未保存的编辑内容"。
    """
    r = get_stream_client(redis_url)
    return r.xadd(
        HIGH_STREAM_TMPL.format(mode=mode),
        {"type": "preview", "task_id": task_id, "snapshot_revision": snapshot_revision},
    )


def enqueue_edit(
    task_id: str,
    owner: str,
    blocks: list[dict] | None,
    base_revision: str = "",
    mode: str = "live",
    redis_url: str = settings.REDIS_URL,
) -> str:
    """API 侧入队：提交一次人工编辑（type=edit）。

    载荷（blocks）可能上百 KB，**不入 Stream**：先落 Mongo，消息只带 draft_id。
    """
    db = get_db()
    draft_id = f"DR-{uuid.uuid4().hex[:10]}"
    db["dr_edit_drafts"].insert_one(
        {
            "draft_id": draft_id,
            "task_id": task_id,
            "owner": owner,
            "base_revision": base_revision,
            "blocks": blocks or [],
            "created_at": datetime.now(timezone.utc),
        }
    )
    r = get_stream_client(redis_url)
    return r.xadd(
        HIGH_STREAM_TMPL.format(mode=mode),
        {
            "type": "resume",
            "task_id": task_id,
            "decision": "edit",
            "owner": owner,
            "base_revision": base_revision,
            "draft_id": draft_id,
            # 兜底：草稿读取失败时仍能应用编辑（v9.1 修复"静默空跑"）
            "blocks_json": json.dumps(blocks or [], ensure_ascii=False),
        },
    )


def worker_loop(mode: str = "live", redis_url: str = settings.REDIS_URL, mongo_url: str = settings.MONGO_URL, *, checkpointer=None) -> None:
    r = get_stream_client(redis_url)
    stream = STREAM_TMPL.format(mode=mode)
    high_stream = HIGH_STREAM_TMPL.format(mode=mode)
    group = GROUP_TMPL.format(mode=mode)
    consumer = WORKER_ID
    queues = [(high_stream, group), (stream, group)]
    for name, grp in queues:
        try:
            r.xgroup_create(name, grp, id="0", mkstream=True)
        except Exception:
            pass

    if checkpointer is None:
        checkpointer = get_checkpointer(redis_url)
    db = get_db(mongo_url)
    _wlog(event="worker_start", worker=WORKER_ID, mode=mode, mongo=mongo_url, redis=redis_url)
    _start_metrics_thread(r, redis_url, mongo_url, high_stream, stream, group)

    while True:
        # 先读高优先级（非阻塞），再阻塞读普通队列
        msgs = []
        try:
            msgs = r.xreadgroup(group, consumer, {high_stream: ">"}, count=1)
        except Exception:
            try:
                r.xgroup_create(high_stream, group, id="0", mkstream=True)
            except Exception:
                pass

        if not msgs:
            try:
                msgs = r.xreadgroup(group, consumer, {stream: ">"}, count=1, block=5000)
            except Exception:
                # 典型场景：Stream/消费组被外部删除（NOGROUP）。自动重建，避免静默空转。
                try:
                    r.xgroup_create(stream, group, id="0", mkstream=True)
                except Exception:
                    pass
                time.sleep(1)
                msgs = []
        for stream_name, entries in msgs:
            for msg_id, fields in entries:
                _process(r, db, checkpointer, stream_name, group, consumer, msg_id, fields)
        _recover_pending(r, db, checkpointer, high_stream, group, consumer)
        _recover_pending(r, db, checkpointer, stream, group, consumer)


def _record_progress(db, task_id: str, node: str) -> None:
    """记录当前执行节点（供 /progress 展示，v9-P3.5）。"""
    try:
        db["dr_tasks"].update_one(
            {"task_id": task_id},
            {"$set": {"progress": {"node": node, "at": datetime.now(timezone.utc)}}},
        )
    except Exception:
        pass


def _note_conflict(r) -> None:
    """租约冲突计数（两个 worker 抢同一任务时发生）。"""
    try:
        r.incr(CONFLICT_KEY)
    except Exception:
        pass


def _pending(r, stream: str, group: str) -> int:
    try:
        info = r.xpending(stream, group)
        return int(info.get("pending", 0)) if isinstance(info, dict) else 0
    except Exception:
        return 0


def _start_metrics_thread(r, redis_url, mongo_url, high_stream, stream, group) -> None:
    """每分钟写一条 worker 指标（pending / 租约冲突）。"""
    import threading

    def loop() -> None:
        while True:
            try:
                db = get_db(mongo_url)
                db["dr_worker_metrics"].insert_one(
                    {
                        "at": datetime.now(timezone.utc),
                        "consumer": WORKER_ID,
                        "pending_high": _pending(r, high_stream, group),
                        "pending_normal": _pending(r, stream, group),
                        "lease_conflicts": int(r.get(CONFLICT_KEY) or 0),
                    }
                )
            except Exception as exc:
                # 指标写不进去说明 Mongo 连接有问题：留下痕迹，别静默
                _wlog(event="metrics_error", error=f"{type(exc).__name__}: {exc}"[:240])
            time.sleep(60)

    threading.Thread(target=loop, daemon=True, name="worker-metrics").start()


PREVIEW_LEASE_TMPL = "dr:lease:preview:{task_id}"


def _process_preview(r, db, stream, group, consumer, msg_id, fields) -> None:
    """按需排版：把当前 doc_model 渲染到 preview/（不覆盖 draft/，不改已保存版本）。"""
    task_id = fields.get("task_id")
    if not task_id:
        r.xack(stream, group, msg_id)
        return
    lease = PREVIEW_LEASE_TMPL.format(task_id=task_id)
    if not r.set(lease, consumer, nx=True, px=LEASE_TTL_MS):
        return
    try:
        task = db["dr_tasks"].find_one(
            {"task_id": task_id},
            {
                "doc_model": 1,
                "claims": 1,
                "case_bundle_path": 1,
                "derivative_bundle_path": 1,
                "numbering": 1,
                "_id": 0,
            },
        )
        if not task or not task.get("doc_model"):
            r.xack(stream, group, msg_id)
            return

        view = build_logical_view(
            json.loads(Path(task["case_bundle_path"]).read_text(encoding="utf-8")),
            json.loads(Path(task["derivative_bundle_path"]).read_text(encoding="utf-8")),
        )
        doc = DocModel.model_validate(task["doc_model"])

        # 预览未保存内容：把快照 blocks 应用到文档模型（不落库、不守卫）
        snapshot_revision = fields.get("snapshot_revision") or ""
        if snapshot_revision:
            from deriv_report.store.edit_snapshots import get_snapshot

            snap = get_snapshot(task_id, snapshot_revision)
            if snap and snap.get("blocks"):
                from deriv_report.contracts.doc_model import Block
                from deriv_report.render.numbering import assign_numbers

                doc.blocks = [Block.model_validate(b) for b in snap["blocks"]]
                numbering = assign_numbers(doc.blocks)
                doc = doc.model_copy(
                    update={
                        "numbering": numbering.as_dict(),
                        "notes": list(doc.notes) + numbering.notes,
                    }
                )

        out_dir = Path("data/reports") / task_id / "preview"
        result = render_report(
            view,
            task.get("claims") or [],
            task_id=task_id,
            out_dir=out_dir,
            draft=True,
            doc=doc,
        )
        revision = revision_of_payload(doc.model_dump(mode="json"))
        if result.ok and result.pdf:
            db["dr_tasks"].update_one(
                {"task_id": task_id},
                {
                    "$set": {
                        "preview_pdf": str(result.pdf),
                        "preview_revision": revision,
                        "preview_at": datetime.now(timezone.utc),
                        "preview_error": None,
                    }
                },
            )
        else:
            db["dr_tasks"].update_one(
                {"task_id": task_id},
                {"$set": {"preview_error": "\n".join(result.log[-5:])}},
            )
        r.xack(stream, group, msg_id)
    finally:
        r.delete(lease)


def _process(r, db, checkpointer, stream, group, consumer, msg_id, fields) -> None:
    msg_type = fields.get("type", "submit")
    if msg_type == "preview":
        _process_preview(r, db, stream, group, consumer, msg_id, fields)
        return
    if msg_type not in ("submit", "resume", "edit"):
        # 未知类型：直接确认，避免被误当成 submit 跑图（新旧版本混跑时的保护）
        r.xack(stream, group, msg_id)
        return
    try:
        if msg_type in ("resume", "edit"):
            # 编辑也走 resume：图上从 review_gate 唤醒 → n7b → n7a（P6 统一路径）
            _process_resume(r, db, checkpointer, stream, group, consumer, msg_id, fields)
        else:
            _process_submit(r, db, checkpointer, stream, group, consumer, msg_id, fields)
    except Exception as exc:
        task_id = fields.get("task_id")
        _wlog(event="task_failed", task_id=task_id, msg_type=msg_type,
              error=f"{type(exc).__name__}: {str(exc)[:500]}")
        if task_id:
            try:
                db["dr_tasks"].update_one(
                    {"task_id": task_id},
                    {"$set": {"status": "FAILED", "outcome": "FAILED",
                              "error": str(exc)[:1000],
                              "finished_at": datetime.now(timezone.utc)}},
                )
            except Exception:
                pass
        try:
            r.xack(stream, group, msg_id)
        except Exception:
            pass


def _save_report_version(db, task_id, html, outcome, label) -> None:
    """保存报告版本（供审核对比）。"""
    if not html:
        return
    version = db["dr_report_versions"].count_documents({"task_id": task_id}) + 1
    db["dr_report_versions"].insert_one(
        {
            "task_id": task_id,
            "version": version,
            "html": html,
            "outcome": outcome,
            "label": label,
            "created_at": datetime.now(timezone.utc),
        }
    )


def _process_submit(r, db, checkpointer, stream, group, consumer, msg_id, fields) -> None:
    task_id = fields.get("task_id")
    if not task_id:
        r.xack(stream, group, msg_id)
        return
    lock_key = LEASE_TMPL.format(task_id=task_id)
    if not r.set(lock_key, consumer, nx=True, px=LEASE_TTL_MS):
        _note_conflict(r)
        return
    try:
        started = datetime.now(timezone.utc)
        db["dr_tasks"].update_one(
            {"task_id": task_id},
            {"$set": {"status": "RUNNING", "started_at": started}},
        )
        online_mode = _as_bool(fields.get("online_mode", False))
        result = run_report(
            task_id,
            fields.get("case_bundle_path", ""),
            fields.get("derivative_bundle_path", ""),
            fields.get("report_type", "HEDGE_STRATEGY_EVAL"),
            checkpointer=checkpointer,
            on_progress=lambda node: _record_progress(db, task_id, node),
            report_edition=fields.get("report_edition", "detailed"),
            online_mode=online_mode,
        )
        finished = datetime.now(timezone.utc)

        # P6：n7a 已在图内执行（n6 → n7a → 审核门禁），这里直接取产物
        artifacts = result.get("draft_artifacts") or {}
        doc_payload = result.get("doc_model")
        edit_revision = revision_of_payload(doc_payload) if doc_payload else ""
        case_path = fields.get("case_bundle_path", "")
        deriv_path = fields.get("derivative_bundle_path", "")
        seal: dict = {}
        if case_path and deriv_path:
            try:
                seal = seal_bundle(case_path, deriv_path).to_dict()
            except OSError:
                seal = {}

        client = db.client
        status = "REPORT_READY" if result.get("outcome") == "SUCCESS" else result.get("outcome")
        with client.start_session() as session:
            with session.start_transaction():
                db["dr_tasks"].update_one(
                    {"task_id": task_id},
                    {"$set": {
                        "task_id": task_id, "status": status,
                        "outcome": result.get("outcome"),
                        "report_type": fields.get("report_type"),
                        "report_edition": result.get("report_edition") or fields.get("report_edition", "detailed"),
                        "online_mode": bool(result.get("online_mode")) or online_mode,
                        "tenant": fields.get("tenant", "default"),
                        "worker_id": consumer, "finished_at": finished,
                        # ---- P4：编辑所需的状态 ----
                        "case_bundle_path": case_path,
                        "derivative_bundle_path": deriv_path,
                        "bundle_seal": seal,
                        "claims": result.get("claims") or [],
                        "doc_model": doc_payload,
                        "numbering": result.get("numbering"),
                        "page_map": result.get("page_map") or {},
                        "edit_revision": edit_revision,
                        "edit_round": 0,
                        "output_paths": {
                            "draft_pdf": result.get("draft_pdf"),
                            "edit_view": artifacts.get("edit_view"),
                            "page_map": artifacts.get("page_map"),
                            "typ": artifacts.get("typ"),
                            "data": artifacts.get("data"),
                            "workdir": artifacts.get("pdf_workdir"),
                        },
                    },
                    "$setOnInsert": {"created_at": started},
                    },
                    upsert=True,
                )
                db["dr_reports"].update_one(
                    {"task_id": task_id},
                    {"$set": {
                        "report_id": f"RPT-{task_id}", "report_version": "1.0.0",
                        "task_id": task_id, "outcome": result.get("outcome"),
                        "html": result.get("html", ""),
                    }},
                    upsert=True,
                )
                db["dr_traces"].insert_one(
                    {"task_id": task_id, "worker_id": consumer, "started_at": started, "finished_at": finished}
                )
        _save_report_version(db, task_id, result.get("html", ""), result.get("outcome"), "draft")
        r.xack(stream, group, msg_id)
    finally:
        r.delete(lock_key)


def _persist_draft_state(db, task_id: str, result: dict, *, status: str, extra: dict | None = None) -> None:
    """把图状态里的草稿产物写回任务文档（submit / edit / reject 共用）。"""
    artifacts = result.get("draft_artifacts") or {}
    doc_payload = result.get("doc_model")
    payload = {
        "status": status,
        "outcome": result.get("outcome"),
        "doc_model": doc_payload,
        "numbering": result.get("numbering"),
        "page_map": result.get("page_map") or {},
        "edit_round": int(result.get("edit_round") or 0),
        "report_edition": result.get("report_edition") or "detailed",
        # n7b 已经算好权威 revision；不要用 python dump 重算（会与 json 哈希不一致）
        "edit_revision": result.get("edit_revision")
        or (revision_of_payload(doc_payload) if doc_payload else ""),
        "edit_report": result.get("edit_report"),
        "output_paths": {
            "draft_pdf": result.get("draft_pdf"),
            "edit_view": artifacts.get("edit_view"),
            "page_map": artifacts.get("page_map"),
            "typ": artifacts.get("typ"),
            "data": artifacts.get("data"),
            "workdir": artifacts.get("pdf_workdir"),
        },
        "updated_at": datetime.now(timezone.utc),
    }
    if extra:
        payload.update(extra)
    _wlog(
        event="persist",
        task_id=task_id,
        status=status,
        edit_round=payload["edit_round"],
        revision=(payload["edit_revision"] or "")[:12],
        blocks=len((doc_payload or {}).get("blocks") or []),
    )
    db["dr_tasks"].update_one({"task_id": task_id}, {"$set": payload}, upsert=True)


def _wlog(**fields) -> None:
    """轻量事件日志：写入 data/worker.log（超过 2MB 时截断），便于定位编辑链路。"""
    try:
        path = Path("data") / "worker.log"
        if path.exists() and path.stat().st_size > 2 * 1024 * 1024:
            path.unlink()
        record = {"at": datetime.now(timezone.utc).isoformat(), **fields}
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _resolve_edit_blocks(db, draft_id: str | None, fields: dict) -> list | None:
    """取编辑块：优先 Mongo 草稿，失败则回退消息里的 blocks_json。"""
    blocks = edit_flow.load_blocks(db, draft_id)
    if blocks is None:
        raw = fields.get("blocks_json") or ""
        if raw:
            try:
                blocks = json.loads(raw)
            except ValueError:
                blocks = None
    return blocks


def _sync_checkpoint_state(checkpointer, db, task_id: str) -> None:
    """以 Mongo 任务文档为准，同步图 checkpoint 的文档与版本号。

    历史任务的 revision 可能来自旧哈希语义（python dump vs json dump），
    与 Mongo 不一致会导致编辑永远 E00 冲突；Mongo 是唯一事实来源。
    """
    try:
        from .runner import build_compiled

        task = db["dr_tasks"].find_one(
            {"task_id": task_id},
            {"doc_model": 1, "numbering": 1, "edit_revision": 1, "edit_round": 1},
        )
        if not task or not task.get("doc_model"):
            return
        app = build_compiled(checkpointer)
        app.update_state(
            {"configurable": {"thread_id": task_id}},
            {
                "doc_model": task["doc_model"],
                "numbering": task.get("numbering") or {},
                "edit_revision": task.get("edit_revision") or "",
                "edit_round": int(task.get("edit_round") or 0),
            },
        )
    except Exception:
        pass


def _process_resume(r, db, checkpointer, stream, group, consumer, msg_id, fields) -> None:
    task_id = fields.get("task_id")
    decision = fields.get("decision", "approve")
    feedback = fields.get("feedback", "")
    targets_raw = fields.get("targets", "") or ""
    targets = [t for t in targets_raw.split(",") if t]
    reviewer = fields.get("reviewer", "")
    force_release = fields.get("force") == "1"
    release_reason = fields.get("reason", "") or ""
    draft_id = fields.get("draft_id")
    if not task_id:
        r.xack(stream, group, msg_id)
        return
    lock_key = LEASE_TMPL.format(task_id=task_id)
    if not r.set(lock_key, consumer, nx=True, px=LEASE_TTL_MS):
        _note_conflict(r)
        return
    try:
        edit_payload = None
        if decision == "edit":
            blocks = _resolve_edit_blocks(db, draft_id, fields)
            _wlog(
                event="edit_resume",
                task_id=task_id,
                draft_id=draft_id,
                blocks=len(blocks) if blocks is not None else None,
                base_revision=fields.get("base_revision", ""),
            )
            if blocks is None:
                # 绝不"静默空跑"：没有编辑内容就明确失败，让前端能提示重试
                db["dr_tasks"].update_one(
                    {"task_id": task_id},
                    {
                        "$set": {
                            "status": "EDIT_FAILED",
                            "edit_error": "编辑载荷丢失（draft 与 blocks_json 均不可用）",
                            "updated_at": datetime.now(timezone.utc),
                        }
                    },
                )
                edit_flow.drop_draft(db, draft_id)
                r.xack(stream, group, msg_id)
                return
            edit_payload = {
                "blocks": blocks,
                "base_revision": fields.get("base_revision", ""),
            }
            db["dr_tasks"].update_one(
                {"task_id": task_id},
                {"$set": {"status": "REGENERATING", "updated_at": datetime.now(timezone.utc)}},
            )
        elif decision != "approve":
            db["dr_tasks"].update_one(
                {"task_id": task_id},
                {"$set": {"status": "REGENERATING", "review_feedback": feedback}},
            )

        if decision == "approve":
            db["dr_tasks"].update_one(
                {"task_id": task_id},
                {"$set": {"status": "PUBLISHING", "updated_at": datetime.now(timezone.utc)}},
            )

        release_override = None
        if decision == "approve" and force_release:            release_override = {
                "reviewer": reviewer,
                "reason": release_reason or "知情放行",
                "at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            }

        # 编辑/发布前先把 checkpoint 对齐到 Mongo（修复历史 revision 漂移）
        if decision in ("edit", "approve"):
            _sync_checkpoint_state(checkpointer, db, task_id)

        result = resume_report(
            task_id,
            decision,
            checkpointer=checkpointer,
            feedback=feedback,
            targets=targets,
            edit_payload=edit_payload,
            reviewer=reviewer,
            release_override=release_override,
            on_progress=lambda node: _record_progress(db, task_id, node),
        )
        _wlog(
            event="resume_result",
            task_id=task_id,
            decision=decision,
            edit_ok=result.get("edit_ok"),
            edit_round=result.get("edit_round"),
            revision=(result.get("edit_revision") or "")[:12],
            doc_blocks=len((result.get("doc_model") or {}).get("blocks") or []),
        )

        if decision == "approve":
            output_paths = result.get("output_paths") or {}
            signature = result.get("signature") or {}
            blocked = bool(result.get("publish_blocked"))
            db["dr_tasks"].update_one(
                {"task_id": task_id},
                {
                    "$set": {
                        "status": (
                            "PUBLISH_BLOCKED"
                            if blocked
                            else ("FINAL" if output_paths.get("pdf") else "SYSTEM_ERROR")
                        ),
                        "publish_blocked": blocked,
                        "release_override": result.get("release_override") or {},
                        "output_paths": output_paths,
                        "signature": signature,
                        "report_hash": result.get("report_hash"),
                        "report_version": (result.get("output_paths") or {}).get("report_version"),
                        "signed_at": signature.get("signed_at"),
                        "finalized_at": datetime.now(timezone.utc),
                    }
                },
            )
            _save_report_version(db, task_id, result.get("html", ""), result.get("outcome"), "final")
        elif decision == "edit":
            if result.get("edit_ok"):
                _persist_draft_state(db, task_id, result, status="REPORT_READY")
            else:
                db["dr_tasks"].update_one(
                    {"task_id": task_id},
                    {
                        "$set": {
                            "status": "EDIT_REJECTED",
                            "edit_report": result.get("edit_report"),
                            "updated_at": datetime.now(timezone.utc),
                        }
                    },
                )
        else:
            status = "REPORT_READY" if result.get("outcome") == "SUCCESS" else result.get("outcome")
            _persist_draft_state(
                db, task_id, result, status=status, extra={"review_feedback": feedback}
            )
            db["dr_reports"].update_one(
                {"task_id": task_id},
                {
                    "$set": {
                        "report_id": f"RPT-{task_id}",
                        "report_version": "1.0.0",
                        "task_id": task_id,
                        "outcome": result.get("outcome"),
                        "html": result.get("html", ""),
                    }
                },
                upsert=True,
            )
            _save_report_version(
                db, task_id, result.get("html", ""), result.get("outcome"), "regenerated"
            )

        edit_flow.drop_draft(db, draft_id)
        r.xack(stream, group, msg_id)
    finally:
        r.delete(lock_key)


def _recover_pending(r, db, checkpointer, stream, group, consumer) -> None:
    try:
        pending = r.xpending_range(stream, group, min="-", max="+", count=10)
    except Exception:
        return
    for entry in pending:
        if entry.get("time_since_delivered") is not None and entry["time_since_delivered"] >= XCLAIM_MIN_IDLE_MS:
            claimed = r.xclaim(stream, group, consumer, min_idle_time=XCLAIM_MIN_IDLE_MS, message_ids=[entry["message_id"]])
            for msg_id, fields in claimed:
                _process(r, db, checkpointer, stream, group, consumer, msg_id, fields)


if __name__ == "__main__":
    import os

    # 必须用 settings（含 directConnection 默认值），不要在这里写死 localhost
    worker_loop(
        mode=os.environ.get("WORKER_MODE", "live"),
        redis_url=settings.REDIS_URL,
        mongo_url=settings.MONGO_URL,
    )
