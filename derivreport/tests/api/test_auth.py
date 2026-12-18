"""身份与授权（v8-A）：401/403、审核人绑定、审计日志。"""

from __future__ import annotations

import bcrypt
from fastapi.testclient import TestClient

from _auth import auth_header
from api.main import app
from api.security import Principal, create_token
from deriv_report.store.mongo import get_db

client = TestClient(app)
TASK = "T-AUTH-1"


def test_write_requires_token():
    resp = client.post(
        "/api/tasks",
        json={
            "task_id": "T-NOAUTH",
            "case_bundle_path": "x.json",
            "derivative_bundle_path": "y.json",
        },
    )
    assert resp.status_code == 401


def test_login_issues_token():
    db = get_db()
    db["dr_users"].delete_many({"username": "alice"})
    db["dr_users"].insert_one(
        {
            "user_id": "u-alice",
            "username": "alice",
            "name": "张三",
            "role": "reviewer",
            "active": True,
            "password_hash": bcrypt.hashpw(b"secret", bcrypt.gensalt()).decode(),
        }
    )
    ok = client.post("/api/auth/login", json={"username": "alice", "password": "secret"})
    assert ok.status_code == 200
    body = ok.json()
    assert body["principal"]["name"] == "张三"

    bad = client.post("/api/auth/login", json={"username": "alice", "password": "wrong"})
    assert bad.status_code == 401


def test_reviewer_comes_from_token_not_body():
    get_db()["dr_reviews"].delete_many({"task_id": TASK})
    resp = client.post(
        f"/api/tasks/{TASK}/review?decision=approve",
        json={"reviewer": "李四"},
        headers=auth_header(name="张三"),
    )
    assert resp.status_code == 200
    assert resp.json()["reviewer"] == "张三"

    review = get_db()["dr_reviews"].find_one({"task_id": TASK})
    assert review["reviewer"] == "张三", "请求体不得覆盖 token 身份"


def test_auditor_cannot_review():
    auditor = auth_header(name="审计员", role="auditor", user_id="u-auditor")
    resp = client.post(f"/api/tasks/{TASK}/review?decision=approve", headers=auditor)
    assert resp.status_code == 403


def test_audit_log_records_actions():
    get_db()["dr_audit_log"].delete_many({"task_id": TASK})
    client.post(
        f"/api/tasks/{TASK}/review?decision=reject&reason=补齐锚点",
        headers=auth_header(name="张三"),
    )
    logs = client.get(
        f"/api/tasks/{TASK}/audit-log", headers=auth_header(name="张三")
    ).json()["logs"]
    assert any(item["action"] == "reject" for item in logs)
    assert logs[0]["actor"]["name"] == "张三"


def test_me_returns_principal():
    resp = client.get("/api/me", headers=auth_header(name="王五"))
    assert resp.status_code == 200
    assert resp.json()["name"] == "王五"


def test_token_expiry_rejected():
    expired = create_token(Principal("u-x", "过期", "reviewer"), ttl_hours=-1)
    resp = client.get("/api/me", headers={"Authorization": f"Bearer {expired}"})
    assert resp.status_code == 401
