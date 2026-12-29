# src/tests/test_api.py
import pytest
from fastapi.testclient import TestClient

from src.lib import api, auth

FAKE_RESULT = {
    "exposure": {"company_name": "欣旺达电子股份有限公司", "company_id": "300207.SZ",
                 "as_of": "2025", "commodity": "碳酸锂", "direction": "买入",
                 "direction_code": "INPUT_COST", "c1": 0.0417, "c2": 0.1667,
                 "red_line_status": "clear",
                 "form_summary": {"company_id": "300207.SZ", "revenue_100m": 130.0}},
    "matches": [], "referenceable": [], "not_referenceable": [], "background": [],
    "advice": "建议：……（经营者语言）", "data_gaps": ["案例方 德方纳米：名义金额未披露"],
    "strategy_learning": {"advice": [
        {"role": "标杆结构（向它学什么）", "company": "德方纳米", "label": "制度化稳健型",
         "structure": {}, "diffs": [], "practices": [], "wording": "向德方纳米学习：制度化执行"},
        {"role": "反面结构（避免什么）", "company": "湖南裕能", "label": "纸面承诺型",
         "why": "授权与执行脱节", "wording": "避免湖南裕能：授权与执行脱节"}]},
}

ADMIN = {"username": "admin", "password": "rc-admin-2026"}
USER = {"username": "tester", "password": "rc-demo-2026"}   # v38：普通用户改 tester（真实环境 admin-only）

FIELDS = {"company_id": "300207.SZ", "company_name": "欣旺达电子股份有限公司",
          "main_business": "消费类锂离子电池模组研发制造", "direction": "买入",
          "lithium_dependence": "主原料", "lithium_cost_ratio": 0.35,
          "revenue_100m": 130.0, "cost_total_100m": 120.0,
          "procurement_mode": "混合", "notional_end_100m": 5.0,
          "notional_purchased_100m": 20.0, "futures_ratio": 0.85,
          "hedge_years_disclosed": 3, "hedge_years_required": 3,
          "debt_ratio": 0.58, "gross_margin": 0.10, "ocf_to_revenue": 0.05,
          "as_of": "2025"}


@pytest.fixture()
def client(monkeypatch, tmp_path):
    auth.ensure_users()
    api._STATE["store"] = {"companies": [{"company_id": "300769.SZ"}]}
    api._STATE["collection"] = None
    api._STATE["user_docs"] = {}
    api._STATE["history_dir"] = str(tmp_path / "analysis_history")   # v36 隔离存档目录
    # v38：真实环境仅 admin——测试用独立账号表注入，不依赖 data/users.json
    import hashlib
    from src.lib import auth as _auth_mod
    _h = lambda s: hashlib.sha256((_auth_mod._SALT + s).encode()).hexdigest()
    monkeypatch.setattr(_auth_mod, '_load_users', lambda: {
        'admin': {'username': 'admin', 'password_hash': _h('rc-admin-2026'), 'role': 'admin'},
        'tester': {'username': 'tester', 'password_hash': _h('rc-demo-2026'), 'role': 'user'}})
    monkeypatch.setattr(api.analyze, "run_analysis",
                        lambda form, store, llm=None, audience="analyst",
                        extra_docs=None: dict(FAKE_RESULT))
    monkeypatch.setattr(api.qa, "answer",
                        lambda q, store, collection=None, llm=None:
                        {"answer": "回答正文", "sources": ["deriv_notes:688275.SH:2025"],
                         "data_gaps": []})
    yield TestClient(api.app, raise_server_exceptions=False)
    api._STATE.pop("history_dir", None)


def _auth(client, creds) -> dict:
    r = client.post("/api/login", json=creds)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_login_ok_and_bad(client):
    ok = client.post("/api/login", json=ADMIN)
    assert ok.status_code == 200 and ok.json()["role"] == "admin"
    bad = client.post("/api/login", json={"username": "admin", "password": "wrong"})
    assert bad.status_code == 401


def test_me_requires_token(client):
    assert client.get("/api/me").status_code == 401
    h = _auth(client, ADMIN)
    me = client.get("/api/me", headers=h).json()
    assert me["role"] == "admin" and me["username"] == "admin"


def test_logout_drops_session(client):
    h = _auth(client, ADMIN)
    assert client.post("/api/logout", headers=h).status_code == 200
    assert client.get("/api/me", headers=h).status_code == 401


def test_analyze_requires_login(client):
    r = client.post("/api/analyze", json={"audience": "analyst", "fields": FIELDS})
    assert r.status_code == 401


def test_analyze_returns_dual_reports(client):
    h = _auth(client, ADMIN)
    r = client.post("/api/analyze", json={"audience": "boss", "fields": FIELDS},
                    headers=h)
    body = r.json()
    assert r.status_code == 200
    assert body["report_boss"] != body["report_analyst"]
    assert "敞口判断" in body["report_analyst"]   # v25 结构断言


# ---------------------------------------------------------------------------
# v35b：一次性下载令牌（浏览器原生下载不带 Authorization 头，令牌即凭据）
# ---------------------------------------------------------------------------

_MINI_REPORT = ("====\nRiskCase 套保风险分析报告｜测试（300750.SZ）｜编号 RC9999999999\n"
                "====\n【一、敞口判断】\n- 测试行\n")


def test_download_token_flow_pdf(client):
    h = _auth(client, ADMIN)
    r = client.post("/api/download/token",
                    json={"kind": "pdf", "report": _MINI_REPORT,
                          "filename": "RiskCase_套保风险分析报告_RC9999999999.pdf"},
                    headers=h)
    assert r.status_code == 200
    url = r.json()["url"]
    got = client.get(url)
    assert got.status_code == 200
    assert got.headers["content-type"].startswith("application/pdf")
    assert got.content[:5] == b"%PDF-"
    disp = got.headers["content-disposition"]
    assert "RC9999999999" in disp and "filename*=UTF-8''" in disp
    assert client.get(url).status_code == 410   # 一次性：二次取作废


def test_download_token_flow_bundle_json(client):
    h = _auth(client, ADMIN)
    r = client.post("/api/download/token",
                    json={"kind": "bundle_json", "bundle_json": '{"a": 1}',
                          "filename": "CaseAnalysisBundle_GEN-x.json"},
                    headers=h)
    assert r.status_code == 200
    got = client.get(r.json()["url"])
    assert got.status_code == 200
    assert got.headers["content-type"].startswith("application/json")
    assert "CaseAnalysisBundle_GEN-x.json" in got.headers["content-disposition"]


def test_download_token_requires_login(client):
    assert client.post("/api/download/token",
                       json={"kind": "pdf", "report": "x", "filename": "x.pdf"}
                       ).status_code == 401


def test_download_token_bad_kind_and_empty_report(client):
    h = _auth(client, ADMIN)
    assert client.post("/api/download/token", json={"kind": "nope", "filename": "x"},
                       headers=h).status_code == 400
    assert client.post("/api/download/token",
                       json={"kind": "pdf", "report": "  ", "filename": "x.pdf"},
                       headers=h).status_code == 400


# ---------------------------------------------------------------------------
# v36：分析历史存档——每次 analyze 完整落盘，可列表/取回/删除
# ---------------------------------------------------------------------------

def test_analyze_saves_history_and_list_get_delete(client):
    h = _auth(client, ADMIN)
    r = client.post("/api/analyze", json={"fields": FIELDS}, headers=h)
    assert r.status_code == 200
    entry = r.json().get("history")
    assert entry and entry["report_no"].startswith("RC")
    assert entry["company_name"] == "欣旺达电子股份有限公司"
    assert entry["form"]                      # 表单参数随档（复用参数用）

    # 列表
    items = client.get("/api/history", headers=h).json()["items"]
    assert len(items) == 1 and items[0]["report_no"] == entry["report_no"]

    # 取回完整结果（与 analyze 响应同构：报告全文 + 匹配明细 + analysis_flow）
    detail = client.get(f"/api/history/{entry['report_no']}", headers=h)
    assert detail.status_code == 200
    body = detail.json()
    assert "敞口判断" in body["report_analyst"]
    assert body["analysis_flow"] and body["bundle"]
    assert body["history"]["saved_at"]

    # 删除 → 列表与文件同步消失
    assert client.delete(f"/api/history/{entry['report_no']}",
                         headers=h).status_code == 200
    assert client.get("/api/history", headers=h).json()["items"] == []
    assert client.get(f"/api/history/{entry['report_no']}",
                      headers=h).status_code == 404


def test_history_requires_login(client):
    assert client.get("/api/history").status_code == 401
    assert client.get("/api/history/RC123").status_code == 401
    assert client.delete("/api/history/RC123").status_code == 401


def test_history_404_for_missing(client):
    h = _auth(client, ADMIN)
    assert client.get("/api/history/RC0000000000", headers=h).status_code == 404


def test_ask_requires_login_and_works(client):
    assert client.post("/api/ask", json={"question": "q"}).status_code == 401
    h = _auth(client, ADMIN)
    r = client.post("/api/ask", json={"question": "万润和裕能像不像？"}, headers=h)
    assert r.status_code == 200 and list(r.json()) == ["answer", "sources", "data_gaps"]


def test_settings_write_admin_only(client, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "ENV_PATH", tmp_path / ".env")
    user_h = _auth(client, USER)
    r = client.post("/api/settings", json={"model": "glm-4-flash"}, headers=user_h)
    assert r.status_code == 403
    admin_h = _auth(client, ADMIN)
    r = client.post("/api/settings", json={"model": "deepseek-chat"}, headers=admin_h)
    assert r.status_code == 200


def test_ingest_admin_only(client, monkeypatch):
    user_h = _auth(client, USER)
    files = [("files", ("301358_test.pdf", b"%PDF", "application/pdf"))]
    r = client.post("/api/ingest?company_id=301358.SZ", files=files, headers=user_h)
    assert r.status_code == 403


def test_upload_requires_login_and_extracts(client, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr("src.lib.ingest._extract_text", lambda p: "上传文本内容")
    files = [("files", ("年报.pdf", b"%PDF fake", "application/pdf"))]
    assert client.post("/api/upload", files=files).status_code == 401
    h = _auth(client, USER)
    r = client.post("/api/upload", files=files, headers=h)
    assert r.status_code == 200 and r.json()["saved"][0]["chars"] > 0
    docs = api._STATE["user_docs"]["tester"]["年报.pdf"]
    assert docs["text"] == "上传文本内容"


def test_analyze_passes_uploaded_docs_to_engine(client, monkeypatch):
    api._STATE["user_docs"]["tester"] = {
        "年报.pdf": {"filename": "年报.pdf", "text": "上传文本内容", "pages": 3}}
    captured: dict = {}

    def fake_run(form, store, llm=None, audience="analyst", extra_docs=None):
        captured["audience"] = audience
        captured["extra_docs"] = extra_docs
        return dict(FAKE_RESULT)

    monkeypatch.setattr(api.analyze, "run_analysis", fake_run)
    h = _auth(client, USER)
    r = client.post("/api/analyze",
                    json={"audience": "boss", "fields": FIELDS,
                          "uploaded": ["年报.pdf"]}, headers=h)
    assert r.status_code == 200
    assert captured["audience"] == "boss"
    assert captured["extra_docs"][0]["text"] == "上传文本内容"
