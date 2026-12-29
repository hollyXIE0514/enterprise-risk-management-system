"""RiskCase 引擎 FastAPI sidecar（Plan B 桥接：FastAPI sidecar 方案）。

前端（Next.js，localhost:3000）调用本服务（localhost:8000），全部业务
逻辑复用 src/lib 引擎函数——本文件只做 HTTP 装配、认证与设置落盘。

认证（v1）：data/users.json 账号（哈希存储）+ 内存会话 token；
- 登录 POST /api/login → {token, role}；后续请求带 Authorization: Bearer <token>
- 普通用户：analyze / ask / 上传自己企业的 PDF
- 管理员：另可 案例库入库（ingest）与 设置修改
设置落盘口径：POST /api/settings 将 LLM_MODEL / LLM_BASE_URL / DEEPSEEK_API_KEY
写入项目根 .env（gitignore），引擎经 _env_or_dotfile 读取——与 CLI 同一配置源。
密钥只写不回显（GET 仅返回 configured 布尔）。
"""
import os
import re
import json
import secrets
import shutil
import time
import urllib.parse
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ValidationError

from src.lib import analysis_flow, analyze, auth, company_view, pdf_export, qa, report, vstore
from src.lib.analyze import CompanyForm
from src.lib.data_store import load_all

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"
UPLOADS_DIR = PROJECT_ROOT / "uploads"

app = FastAPI(title="RiskCase 引擎 API", version="1.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 运行期状态（lifespan 装载；测试可直改 _STATE 注入替身）
_STATE: dict = {"store": {}, "collection": None, "user_docs": {}}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _STATE["store"] = load_all(str(PROJECT_ROOT / "data"))
    _STATE["collection"] = _load_collection()
    auth.ensure_users()
    yield


def _load_collection():
    """问答向量路装载（vstore.load：vector_store 未重建 → None，退结构化单路）。"""
    return vstore.load()


class LoginRequest(BaseModel):
    username: str
    password: str


class AnalyzeRequest(BaseModel):
    audience: str = "analyst"
    fields: dict  # CompanyForm 字段集（不含表单标记键）
    uploaded: list[str] = []  # 用户上传资料的文件名（本会话已上传者）


class AskRequest(BaseModel):
    question: str


class SettingsUpdate(BaseModel):
    api_key: str | None = None
    model: str | None = None
    base_url: str | None = None


def _current_user(request: Request) -> dict | None:
    """Authorization: Bearer <token> → 会话信息；无效 None。"""
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    return auth.verify_token(token) if token else None


def require_roles(*roles: str):
    """构造角色门槛依赖：未登录 401；角色不符 403。"""

    def dependency(request: Request) -> dict:
        user = _current_user(request)
        if user is None:
            raise HTTPException(401, "未登录或会话已失效，请重新登录")
        if user["role"] not in roles:
            raise HTTPException(403, "当前账号无此操作权限")
        return user

    return dependency


def _upsert_env(keys: dict[str, str]) -> None:
    """更新项目根 .env 的指定键（存在则替换，缺失则追加；其余行原样保留）。"""
    lines = (ENV_PATH.read_text(encoding="utf-8").splitlines()
             if ENV_PATH.exists() else [])
    for key, value in keys.items():
        prefixed = f"{key}="
        for i, line in enumerate(lines):
            if line.strip().startswith(f"{key}="):
                lines[i] = f"{key}={value}"
                break
        else:
            lines.append(f"{key}={value}")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _read_env_values() -> dict[str, str]:
    vals: dict[str, str] = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, _, v = line.partition("=")
                vals.setdefault(k.strip(), v.strip())
    return vals


@app.get("/api/health")
def health() -> dict:
    companies = _STATE["store"].get("companies") or []
    return {"status": "ok", "companies": len(companies),
            "vector": _STATE["collection"] is not None}


@app.post("/api/login")
def login(req: LoginRequest) -> dict:
    user = auth.verify_login(req.username, req.password)
    if user is None:
        raise HTTPException(401, "用户名或密码错误")
    token = auth.issue_token(user["username"], user["role"])
    return {"token": token, "username": user["username"],
            "role": user["role"], "display_name": user["display_name"]}


@app.post("/api/logout")
def logout(request: Request) -> dict:
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    auth.drop_token(token)
    return {"ok": True}


@app.get("/api/me")
def me(request: Request) -> dict:
    user = _current_user(request)
    if user is None:
        raise HTTPException(401, "未登录或会话已失效，请重新登录")
    return user


@app.post("/api/analyze")
def analyze_endpoint(req: AnalyzeRequest,
                     user: dict = Depends(require_roles("admin", "user"))) -> dict:
    if req.audience not in ("analyst", "boss"):
        raise HTTPException(400, f"未知读者身份：{req.audience}")
    try:
        form = CompanyForm(**req.fields)
    except ValidationError as exc:
        raise HTTPException(400, f"表单校验失败：{exc}") from exc
    extra_docs = None
    if req.uploaded:
        docs = (_STATE["user_docs"].get(user["username"]) or {})
        extra_docs = [docs[f] for f in req.uploaded if f in docs] or None
    try:
        result = analyze.run_analysis(form, _STATE["store"],
                                      audience=req.audience, extra_docs=extra_docs)
    except RuntimeError as exc:  # 案例库为空等 fail-loud
        raise HTTPException(500, str(exc)) from exc
    flow = analysis_flow.build_analysis_flow(result, _STATE["store"],
                                             PROJECT_ROOT / "data")
    # v14 D：策略画像层注入 result（报告渲染与前端同源）
    result["strategy_learning"] = flow.get("strategy_learning")
    response = {**result,
                "scatter": company_view.scatter_from_result(result, _STATE["store"]),
                "analysis_flow": flow,
                "bundle": analysis_flow.build_bundle(result["exposure"], flow, result, _STATE["store"]),
                "report_analyst": report.render_report(result, "analyst",
                                                       risk_quant=flow.get("risk_quant"),
                                                       scenario_anchor=flow.get("scenario_anchor")),
                "report_boss": report.render_report(result, "boss",
                                                    risk_quant=flow.get("risk_quant"),
                                                    scenario_anchor=flow.get("scenario_anchor"))}
    # v36：每次分析完整存档（历史可回看/复用）；失败不影响本次响应
    try:
        response["history"] = _save_history(response)
    except Exception:
        pass
    return response


class ReportPdfRequest(BaseModel):
    report: str   # render_report 产出的报告文本（report_analyst），确定性转排
    filename: str | None = None   # 可选指定文件名；缺省从报告编号 RC 推导


@app.post("/api/report/pdf")
def report_pdf_endpoint(req: ReportPdfRequest,
                        user: dict = Depends(require_roles("admin", "user"))) -> Response:
    """报告 PDF 导出（v35）：文本 → PDF 确定性转排，不调 LLM、不重算分数。"""
    if not req.report.strip():
        raise HTTPException(400, "report 文本为空，无法导出")
    try:
        pdf = pdf_export.render_pdf(req.report)
    except Exception as exc:   # fail-loud：排版失败不能静默返回坏文件
        raise HTTPException(500, f"PDF 生成失败：{exc}") from exc
    # v35b：文件名带报告编号（RFC 5987 UTF-8 编码中文，ASCII 兜底名保证老客户端不炸）
    no = re.search(r"编号 (RC\d+)", req.report)
    fname = req.filename or (f"RiskCase_套保风险分析报告_{no.group(1)}.pdf"
                             if no else "RiskCase_套保风险分析报告.pdf")
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition":
                             "attachment; filename=\"riskcase-report.pdf\"; "
                             f"filename*=UTF-8''{urllib.parse.quote(fname)}"})


# ---------------------------------------------------------------------------
# v35b：一次性下载令牌——浏览器原生下载不带 Authorization 头，前端先（带
# 登录态）换一个 120s 单次令牌，再用 GET /api/download?dl= 触发浏览器原生
# 下载。文件名完全由服务端 Content-Disposition 决定，不经过 blob/anchor
# download 属性（用户 Edge 实测 blob 方案文件名退化为 GUID——弃用）。
# ---------------------------------------------------------------------------

_DL_TOKENS: dict[str, dict] = {}   # token -> {kind, report, bundle, filename, exp}


class DownloadTokenRequest(BaseModel):
    kind: str                      # "pdf"（report 转排）| "bundle_json"（原文下发）
    filename: str | None = None
    report: str | None = None      # kind=pdf 必填
    bundle_json: str | None = None  # kind=bundle_json 必填


def _issue_download_token(kind: str, filename: str | None,
                          report: str | None, bundle_json: str | None) -> dict:
    if kind not in ("pdf", "bundle_json"):
        raise HTTPException(400, f"未知下载类型：{kind}")
    if kind == "pdf" and not (report or "").strip():
        raise HTTPException(400, "report 文本为空，无法导出")
    if kind == "bundle_json" and not bundle_json:
        raise HTTPException(400, "bundle_json 为空")
    token = secrets.token_urlsafe(24)
    _DL_TOKENS[token] = {"kind": kind, "report": report, "bundle": bundle_json,
                         "filename": filename, "exp": time.time() + 120}
    return {"token": token, "url": f"/api/download?dl={token}"}


@app.post("/api/download/token")
def download_token_endpoint(req: DownloadTokenRequest,
                            user: dict = Depends(require_roles("admin", "user"))) -> dict:
    return _issue_download_token(req.kind, req.filename, req.report, req.bundle_json)


@app.get("/api/download")
def download_endpoint(dl: str) -> Response:
    """一次性令牌换取文件（无 Authorization 头——令牌即凭据，120s 单次有效）。"""
    item = _DL_TOKENS.pop(dl, None)
    if item is None or item["exp"] < time.time():
        raise HTTPException(410, "下载令牌无效或已过期，请重新点击下载按钮")
    if item["kind"] == "pdf":
        try:
            data = pdf_export.render_pdf(item["report"])
        except Exception as exc:
            raise HTTPException(500, f"PDF 生成失败：{exc}") from exc
        media = "application/pdf"
        no = re.search(r"编号 (RC\d+)", item["report"] or "")
        fname = (item["filename"]
                 or (f"RiskCase_套保风险分析报告_{no.group(1)}.pdf" if no
                     else "RiskCase_套保风险分析报告.pdf"))
        fallback = "riskcase-report.pdf"
    else:
        data = (item["bundle"] or "").encode("utf-8")
        media = "application/json"
        fname = item["filename"] or "CaseAnalysisBundle.json"
        fallback = "caseanalysisbundle.json"
    return Response(data, media_type=media,
                    headers={"Content-Disposition":
                             f'attachment; filename="{fallback}"; '
                             f"filename*=UTF-8''{urllib.parse.quote(fname)}"})


@app.get("/api/companies")
def companies_endpoint(user: dict = Depends(require_roles("admin", "user"))) -> dict:
    """案例库总览：全部企业卡片（覆盖率与红线状态，确定性计算）。"""
    return {"companies": [company_view.company_card(c, _STATE["store"])
                          for c in (_STATE["store"].get("companies") or [])]}


# ---------------------------------------------------------------------------
# v36：分析历史存档——每次 analyze 完整结果落盘（data/analysis_history/，
# data/ 已 gitignore），可随时打开回看、复用表单参数（负责人需求：免重填）
# ---------------------------------------------------------------------------

def _hist_dir() -> Path:
    d = _STATE.get("history_dir") or (PROJECT_ROOT / "data" / "analysis_history")
    Path(d).mkdir(parents=True, exist_ok=True)
    return Path(d)


def _save_history(result: dict) -> dict:
    """完整结果落盘 + 索引更新（新条目插队首部，封顶 200 条）。"""
    saved_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    exp = result.get("exposure") or {}
    m = re.search(r"编号 (RC\d+)", result.get("report_analyst") or "")
    report_no = m.group(1) if m else f"RC{datetime.now().strftime('%y%m%d%H%M%S%f')[:10]}"
    entry = {"report_no": report_no,
             "saved_at": saved_at,
             "company_name": exp.get("company_name") or "?",
             "company_id": exp.get("company_id") or "?",
             "commodity": exp.get("commodity") or "?",
             "as_of": str(exp.get("as_of") or "?"),
             "form": exp.get("form_summary") or {}}
    path = _hist_dir() / f"{report_no}.json"
    path.write_text(json.dumps({**result, "history": entry}, ensure_ascii=False),
                    encoding="utf-8")
    index_path = _hist_dir() / "index.json"
    idx: list = []
    if index_path.exists():
        try:
            idx = json.loads(index_path.read_text(encoding="utf-8"))
        except Exception:
            idx = []
    idx = [x for x in idx if x.get("report_no") != report_no]
    idx.insert(0, entry)
    index_path.write_text(json.dumps(idx[:200], ensure_ascii=False), encoding="utf-8")
    return entry


@app.get("/api/history")
def history_list_endpoint(user: dict = Depends(require_roles("admin", "user"))) -> dict:
    index_path = _hist_dir() / "index.json"
    if not index_path.exists():
        return {"items": []}
    try:
        items = json.loads(index_path.read_text(encoding="utf-8"))
    except Exception:
        items = []
    return {"items": items}


@app.get("/api/history/{report_no}")
def history_detail_endpoint(report_no: str,
                            user: dict = Depends(require_roles("admin", "user"))) -> dict:
    """取回单次分析的完整结果（与 /api/analyze 响应同构，前端可直接渲染）。"""
    path = _hist_dir() / f"{report_no}.json"
    if not path.exists():
        raise HTTPException(404, f"历史报告不存在：{report_no}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(500, f"历史报告读取失败：{exc}") from exc


@app.delete("/api/history/{report_no}")
def history_delete_endpoint(report_no: str,
                            user: dict = Depends(require_roles("admin", "user"))) -> dict:
    path = _hist_dir() / f"{report_no}.json"
    if path.exists():
        path.unlink()
    index_path = _hist_dir() / "index.json"
    if index_path.exists():
        try:
            idx = json.loads(index_path.read_text(encoding="utf-8"))
        except Exception:
            idx = []
        idx = [x for x in idx if x.get("report_no") != report_no]
        index_path.write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
    return {"ok": True}


@app.get("/api/products")
def products_endpoint(user: dict = Depends(require_roles("admin", "user"))) -> dict:
    """产品中心：期货品种列表（品种介绍/用途/交易所交易规则）。"""
    return {"products": _STATE["store"].get("products") or []}


@app.get("/api/products/{product_id}")
def product_detail_endpoint(product_id: str,
                            user: dict = Depends(require_roles("admin", "user"))) -> dict:
    p = next((x for x in (_STATE["store"].get("products") or [])
              if x.get("product_id") == product_id), None)
    if p is None:
        raise HTTPException(404, f"产品中心中不存在品种：{product_id}")
    return p


@app.get("/api/company/{company_id}")
def company_detail_endpoint(company_id: str,
                            user: dict = Depends(require_roles("admin", "user"))) -> dict:
    """企业 Wiki 详情：档案 + 指标 + 缺口 + 相似企业 top N（确定性算分）。"""
    detail = company_view.company_detail(company_id, _STATE["store"])
    if detail is None:
        raise HTTPException(404, f"案例库中不存在企业：{company_id}")
    return detail


@app.post("/api/ask")
def ask_endpoint(req: AskRequest,
                 user: dict = Depends(require_roles("admin", "user"))) -> dict:
    return qa.answer(req.question, _STATE["store"], collection=_STATE["collection"])


@app.get("/api/settings")
def settings_get(user: dict = Depends(require_roles("admin", "user"))) -> dict:
    """密钥只回 configured 布尔，不回显明文（可审计纪律延续）。"""
    env = _read_env_values()
    key_from_env_file = env.get("DEEPSEEK_API_KEY", "")
    key_set = bool(os.environ.get("DEEPSEEK_API_KEY") or key_from_env_file)
    model = os.environ.get("LLM_MODEL") or env.get("LLM_MODEL") or "deepseek-chat"
    base = os.environ.get("LLM_BASE_URL") or env.get("LLM_BASE_URL") or "https://api.deepseek.com"
    return {"api_key_configured": key_set, "model": model, "base_url": base}


@app.post("/api/settings")
def settings_post(req: SettingsUpdate,
                  user: dict = Depends(require_roles("admin"))) -> dict:
    keys = {k: v for k, v in
            {"DEEPSEEK_API_KEY": req.api_key,
             "LLM_MODEL": req.model,
             "LLM_BASE_URL": req.base_url}.items() if v}
    if keys:
        _upsert_env(keys)
    return {"updated": list(keys)}


@app.post("/api/upload")
def upload_pdf(files: list[UploadFile],
               user: dict = Depends(require_roles("admin", "user"))) -> dict:
    """用户上传自己企业的 PDF（年报/公告等）→ 抽取文本，进入当次分析上下文。"""
    docs = _STATE["user_docs"].setdefault(user["username"], {})
    saved = []
    from src.lib.ingest import _extract_text
    for f in files:
        if not (f.filename or "").lower().endswith(".pdf"):
            raise HTTPException(400, f"仅支持 PDF：{f.filename}")
        out = UPLOADS_DIR / user["username"]
        out.mkdir(parents=True, exist_ok=True)
        dest = out / Path(f.filename).name
        f.file.seek(0)
        dest.write_bytes(f.file.read())
        text = _extract_text(str(dest))
        docs[dest.name] = {"filename": dest.name, "text": text,
                           "pages": text.count("\f") + 1 if text else 0}
        saved.append({"filename": dest.name, "chars": len(text),
                      "scanned": not bool(text.strip())})
    return {"saved": saved,
            "note": "扫描件（无文本层）已登记，不参与分析；文本将作为用户上传资料进入当次分析上下文"}


@app.post("/api/ingest")
def ingest_endpoint(company_id: str,
                    files: list[UploadFile],
                    user: dict = Depends(require_roles("admin"))) -> dict:
    """管理员：上传案例库公告 PDF 并入库（重建向量库——需独占，入库期间勿用其他功能）。"""
    staging = PROJECT_ROOT / "uploads" / "_ingest_staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)
    for f in files:
        if not (f.filename or "").lower().endswith(".pdf"):
            raise HTTPException(400, f"仅支持 PDF：{f.filename}")
        (staging / Path(f.filename).name).write_bytes(f.file.read())
    from src.lib.ingest import ingest_all
    result = ingest_all({company_id: str(staging)})
    shutil.rmtree(staging, ignore_errors=True)
    _STATE["collection"] = _load_collection()  # 重建后运行期刷新句柄
    return result


app.router.lifespan_context = lifespan
