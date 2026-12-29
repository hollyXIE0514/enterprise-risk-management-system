"""Native report service for the local workbench. Originals are never edited."""
import os
import shutil
import sys
from threading import Lock

from .archive import HOME, ROOT, checked, load, read, resolve_archive_edition

COPIES = HOME/"reports/inputs"
WRITER = "model-main-v1"
os.environ["WORKBENCH_REPORT_ROOT"] = str(COPIES)
os.environ["DR_STATIC_ROOT"] = str(HOME/"report-static")


def review_task_name(stamp: str, params: dict, edition: str, is_ai: bool) -> str:
    from deriv_report.report_spec import REPORT_EDITION_LITE

    if is_ai:
        return "REVIEW-" + stamp + ("-lite-ai" if edition == REPORT_EDITION_LITE else "-ai")
    suffix = {"research-v3": "-v3", "analysis-v2": "-v2"}.get(params.get("narrative_version"), "")
    return "REVIEW-" + stamp + suffix + ("-lite" if edition == REPORT_EDITION_LITE else "")


def review_policy(summary: dict, is_ai: bool) -> tuple[bool, str]:
    """返回 (online_mode, writer)：离线归档普通复核保持离线；研究稿副本单独在线授权。"""
    if is_ai:
        return True, "research-ai"
    archive_online = bool(
        summary.get("run_mode") == "online"
        or summary.get("online_mode") is True
        or summary.get("online")
    )
    writer = WRITER if (archive_online and os.environ.get("WORKBENCH_MAIN_CHAIN_AI") == "1") else "offline"
    return archive_online, writer


def serve():
    import bcrypt
    import uvicorn
    from fastapi import Depends, HTTPException, Request
    from fastapi.responses import HTMLResponse
    from api.main import app, create_task, TaskCreateRequest, login, LoginRequest
    from .local_login import same_origin, preset_password
    from api.security import require_role
    from deriv_report.store.indexes import ensure_indexes
    from deriv_report.store.mongo import get_db

    db = get_db()
    ensure_indexes(db)
    for role,name in [("reviewer","仿真复核员"),("auditor","仿真审计员")]:
        password = (HOME/"local-access.txt").read_bytes()
        db.dr_users.update_one({"username":role},{"$setOnInsert":dict(username=role,name=name,role=role,
              user_id="desk-"+role,active=True,password_hash=bcrypt.hashpw(password,bcrypt.gensalt()).decode())},upsert=True)
    lock=Lock()

    @app.post("/api/workbench/login")
    def local_login(request: Request, payload: dict):
        username = payload.get("username")
        if not same_origin(request.headers, 8791) or username not in ("reviewer", "auditor"):
            raise HTTPException(403, "请选择本机报告仿真角色")
        result = login(LoginRequest(username=username, password=preset_password()))
        if result["principal"]["role"] != username:
            raise HTTPException(403, "预设角色不匹配，请手动登录")
        return result

    @app.get("/desk/{stamp}", response_class=HTMLResponse)
    def entry(stamp:str):
        from .archive import STAMP
        if not STAMP.fullmatch(stamp):
            raise HTTPException(404)
        return (ROOT/"workbench/review.html").read_text(encoding="utf8")

    @app.post("/desk/{stamp}")
    def review(stamp:str,request:Request,principal=Depends(require_role("reviewer"))):
        try:
            folder,s=load(stamp,True)
        except (OSError, ValueError, KeyError) as exc:
            raise HTTPException(409,"来源或报告核验失败") from exc
        params=read(checked(folder,"derivative-v3.json"))["model_runs"][0].get("parameters") or {}
        from deriv_report.report_spec import REPORT_EDITION_LITE, normalize_edition

        try:
            edition = resolve_archive_edition(folder, s)
        except ValueError as exc:
            raise HTTPException(409, f"无法确认归档报告版本，请人工核实：{exc}") from exc
        # Keep older detailed drafts addressable; lite copies carry explicit edition suffix.
        is_ai = False
        if request.headers.get("x-workbench-ai")=="generate":
            if not same_origin(request.headers,8791):
                raise HTTPException(403,"请从本机报告页面创建研究稿")
            if params.get("narrative_version")!="research-v3":
                raise HTTPException(409,"请先在方案比较中生成新版多方案报告")
            is_ai = True
        task = review_task_name(stamp, params, edition, is_ai)
        online_mode, writer = review_policy(s, is_ai)

        def compatible(row) -> bool:
            return (
                normalize_edition(row.get("report_edition") or "detailed") == edition
                and (row.get("writer") or "offline") == writer
                and row.get("archive_stamp") == stamp
                and row.get("source_pdf") == s["pdf_sha256"]
            )

        def with_suffix(base: str, suffix: str) -> str:
            return base[:-3] + suffix + "-ai" if base.endswith("-ai") else base + suffix

        candidates = [task]
        if writer == WRITER:
            candidates.append(with_suffix(task, "-model"))
        if writer == "offline":
            candidates.append(with_suffix(task, "-offline"))
        candidates.extend([
            with_suffix(task, f"-{edition}"),
            with_suffix(task, f"-{edition}-{writer}"),
        ])
        copy_note = None
        if edition == REPORT_EDITION_LITE:
            legacy_task = task[:-5] if (not is_ai and task.endswith("-lite")) else (
                task[:-8] + "-ai" if (is_ai and task.endswith("-lite-ai")) else task)
            legacy_row = db.dr_tasks.find_one({"task_id": legacy_task})
            if legacy_row and normalize_edition(legacy_row.get("report_edition") or "detailed") != edition:
                copy_note = "已保留旧版本副本中的人工内容，并新建精炼版复核副本"
        chosen = None
        existing_row = None
        for cand in candidates:
            row = db.dr_tasks.find_one({"task_id": cand})
            if row is None:
                chosen = cand
                existing_row = None
                break
            if compatible(row):
                chosen = cand
                existing_row = row
                break
        if chosen is None:
            for idx in range(2, 20):
                cand = with_suffix(task, f"-{edition}-{idx}")
                row = db.dr_tasks.find_one({"task_id": cand})
                if row is None:
                    chosen = cand
                    existing_row = None
                    break
                if compatible(row):
                    chosen = cand
                    existing_row = row
                    break
        if chosen is None:
            raise HTTPException(409,"无法为当前报告版本建立兼容的复核副本")
        if chosen != task:
            copy_note = f"已保留原副本，另建 {edition} 版本副本"
        task = chosen
        destination=COPIES/task
        with lock:
            if existing_row is None:
                if task.endswith("-ai") and os.environ.get("WORKBENCH_AI_AVAILABLE")!="1":
                    raise HTTPException(409,"未配置模型写作密钥。请在根目录 .env 填写 DEEPSEEK_API_KEY 后重启工作台。离线版仍可使用。")
                destination.mkdir(parents=True,exist_ok=True)
                for name in ("case-v3.json","derivative-v3.json"):
                    shutil.copyfile(checked(folder,name),destination/name)
                req=TaskCreateRequest(task_id=task,case_bundle_path=str(destination/"case-v3.json"),
                    derivative_bundle_path=str(destination/"derivative-v3.json"),
                    report_type="SYNTHETIC_MULTIBATCH" if "comparison_ids" in s else "SYNTHETIC_FUTURES",
                    report_edition=edition, online_mode=online_mode)
                create_task(req,request,principal)
                db.dr_tasks.update_one({"task_id":task},{"$set":dict(archive_stamp=stamp,
                    source_task=s["task_id"],source_generation=s["generation_id"],source_pdf=s["pdf_sha256"],
                    writer=writer,report_edition=edition,online_mode=online_mode)})
            row=db.dr_tasks.find_one({"task_id":task})
            if row.get("archive_stamp")!=stamp or row.get("source_pdf")!=s["pdf_sha256"]:
                raise HTTPException(409,"复核任务与原报告不一致")
        out = {"task_id":task,"status":row["status"],"report_edition":edition,"online_mode":online_mode}
        if copy_note:
            out["copy_note"] = copy_note
        return out

    uvicorn.run(app,host="127.0.0.1",port=8791)


def worker():
    from langgraph.checkpoint.sqlite import SqliteSaver
    from worker.main import worker_loop
    with SqliteSaver.from_conn_string(str(HOME/"reports/checkpoint.sqlite")) as saver:
        worker_loop(checkpointer=saver)


if __name__=="__main__":
    serve() if sys.argv[1]=="api" else worker()
