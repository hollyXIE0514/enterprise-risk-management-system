"""企业单点登录预留接口：OIDC 配置、授权入口和回调契约。

本期不接真实身份提供方：未配置时入口隐藏，配置后回调明确返回“未接入”，
不创建会话，本地账号继续可用。
"""

from __future__ import annotations

import os
import secrets
import sqlite3
from urllib.parse import urlencode


def config() -> dict:
    issuer = os.environ.get("HAA_OIDC_ISSUER", "").strip()
    client_id = os.environ.get("HAA_OIDC_CLIENT_ID", "").strip()
    redirect = os.environ.get("HAA_OIDC_REDIRECT_URI", "").strip()
    return {
        "enabled": bool(issuer and client_id and redirect),
        "issuer": issuer,
        "clientId": client_id,
        "redirectUri": redirect,
    }


def authorize_url(state: str | None = None) -> str:
    cfg = config()
    if not cfg["enabled"]:
        raise ValueError("SSO 未配置，无法发起企业登录")
    state = state or secrets.token_urlsafe(16)
    params = {
        "response_type": "code",
        "client_id": cfg["clientId"],
        "redirect_uri": cfg["redirectUri"],
        "scope": "openid profile email",
        "state": state,
    }
    return cfg["issuer"].rstrip("/") + "/authorize?" + urlencode(params)


def login_payload() -> dict:
    cfg = config()
    payload = dict(cfg)
    payload["loginUrl"] = authorize_url() if cfg["enabled"] else None
    return payload


def callback(conn: sqlite3.Connection, code: str, state: str) -> dict:
    if not config()["enabled"]:
        raise ValueError("SSO 未配置，无法完成企业登录")
    if not code:
        raise ValueError("缺少授权码")
    raise ValueError("SSO 回调已预留，尚未接入身份提供方，请使用本地账号登录")
