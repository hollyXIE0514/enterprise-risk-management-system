# src/tests/test_api.py
import pytest
from fastapi.testclient import TestClient

from src.lib import api, auth

FAKE_RESULT = {
    "exposure": {"company_name": "欣旺达电子股份有限公司", "company_id": "300207.SZ",
                 "as_of": "2025", "commodity": "碳酸锂", "direction": "买入",
                 "direction_code": "INPUT_COST", "c1": 0.0417, "c2": 0.1667,
                 "red_line_status": "clear"},
    "matches": [], "referenceable": [], "not_referenceable": [], "background": [],
    "advice": "建议：……（经营者语言）", "data_gaps": ["案例方 德方纳米：名义金额未披露"],
}

ADMIN = {"username": "admin", "password": "rc-admin-2026"}
USER = {"username": "demo", "password": "rc-demo-2026"}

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
def client(monkeypatch):
    auth.ensure_users()
    api._STATE["store"] = {"companies": [{"company_id": "300769.SZ"}]}
    api._STATE["collection"] = None
    api._STATE["user_docs"] = {}
    monkeypatch.setattr(api.analyze, "run_analysis",
                        lambda form, store, llm=None, audience="analyst",
                        extra_docs=None: dict(FAKE_RESULT))
    monkeypatch.setattr(api.qa, "answer",
                        lambda q, store, collection=None, llm=None:
                        {"answer": "回答正文", "sources": ["deriv_notes:688275.SH:2025"],
                         "data_gaps": []})
    return TestClient(api.app, raise_server_exceptions=False)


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
    assert "反面教材" in body["report_analyst"] or "不可参照" in body["report_analyst"]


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
    docs = api._STATE["user_docs"]["demo"]["年报.pdf"]
    assert docs["text"] == "上传文本内容"


def test_analyze_passes_uploaded_docs_to_engine(client, monkeypatch):
    api._STATE["user_docs"]["demo"] = {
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
