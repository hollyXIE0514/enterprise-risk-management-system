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
import shutil
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ValidationError

from src.lib import analyze, auth, company_view, qa, report, vstore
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
    return {**result,
            "scatter": company_view.scatter_from_result(result, _STATE["store"]),
            "report_analyst": report.render_report(result, "analyst"),
            "report_boss": report.render_report(result, "boss")}


@app.get("/api/companies")
def companies_endpoint(user: dict = Depends(require_roles("admin", "user"))) -> dict:
    """案例库总览：全部企业卡片（覆盖率与红线状态，确定性计算）。"""
    return {"companies": [company_view.company_card(c, _STATE["store"])
                          for c in (_STATE["store"].get("companies") or [])]}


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
