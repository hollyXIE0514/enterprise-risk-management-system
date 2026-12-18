"""登录与会话：PBKDF2 密码哈希，Bearer token，标准库实现。"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
from datetime import datetime, timedelta

ITERATIONS = 120_000
TOKEN_HOURS = 8


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS)
    return digest.hex(), salt


def verify_password(password: str, password_hash: str, salt: str) -> bool:
    candidate, _ = hash_password(password, salt)
    return secrets.compare_digest(candidate, password_hash)


def entity_ids(conn: sqlite3.Connection, user_id: str) -> list[str]:
    return [r["entity_id"] for r in conn.execute(
        "SELECT entity_id FROM user_entity WHERE user_id = ? ORDER BY entity_id", (user_id,)
    ).fetchall()]


def create_user(conn: sqlite3.Connection, user_id: str, username: str, name: str, role: str,
                password: str, entity_ids_list: list[str] | None = None) -> None:
    password_hash, salt = hash_password(password)
    conn.execute(
        """INSERT OR IGNORE INTO app_user (id, username, name, role, password_hash, salt)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (user_id, username, name, role, password_hash, salt),
    )
    for entity_id in entity_ids_list or []:
        conn.execute(
            "INSERT OR IGNORE INTO user_entity (user_id, entity_id) VALUES (?, ?)",
            (user_id, entity_id),
        )


def set_password(conn: sqlite3.Connection, user_id: str, password: str) -> None:
    if len(password) < 8:
        raise ValueError("密码至少 8 位")
    password_hash, salt = hash_password(password)
    conn.execute("UPDATE app_user SET password_hash = ?, salt = ? WHERE id = ?",
                 (password_hash, salt, user_id))
    conn.execute("DELETE FROM session WHERE user_id = ?", (user_id,))


def set_active(conn: sqlite3.Connection, user_id: str, active: bool) -> None:
    conn.execute("UPDATE app_user SET active = ? WHERE id = ?", (1 if active else 0, user_id))
    if not active:
        conn.execute("DELETE FROM session WHERE user_id = ?", (user_id,))


def set_entities(conn: sqlite3.Connection, user_id: str, entity_ids_list: list[str]) -> None:
    conn.execute("DELETE FROM user_entity WHERE user_id = ?", (user_id,))
    for entity_id in entity_ids_list:
        conn.execute("INSERT OR IGNORE INTO user_entity (user_id, entity_id) VALUES (?, ?)",
                     (user_id, entity_id))


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> dict | None:
    row = conn.execute("SELECT * FROM app_user WHERE username = ? AND active = 1", (username,)).fetchone()
    if row is None or not verify_password(password, row["password_hash"], row["salt"]):
        return None
    return {"id": row["id"], "username": row["username"], "name": row["name"], "role": row["role"],
            "entityIds": entity_ids(conn, row["id"])}


def issue_token(conn: sqlite3.Connection, user: dict) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now()
    conn.execute(
        "INSERT INTO session (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, user["id"], now.isoformat(timespec="seconds"), (now + timedelta(hours=TOKEN_HOURS)).isoformat(timespec="seconds")),
    )
    conn.commit()
    return token


def resolve(conn: sqlite3.Connection, token: str | None) -> dict | None:
    if not token:
        return None
    row = conn.execute(
        """SELECT u.id, u.username, u.name, u.role, s.expires_at
           FROM session s JOIN app_user u ON u.id = s.user_id
           WHERE s.token = ? AND u.active = 1""",
        (token,),
    ).fetchone()
    if row is None:
        return None
    if datetime.fromisoformat(row["expires_at"]) < datetime.now():
        conn.execute("DELETE FROM session WHERE token = ?", (token,))
        conn.commit()
        return None
    return {"id": row["id"], "username": row["username"], "name": row["name"], "role": row["role"],
            "entityIds": entity_ids(conn, row["id"])}


def revoke(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM session WHERE token = ?", (token,))
    conn.commit()
