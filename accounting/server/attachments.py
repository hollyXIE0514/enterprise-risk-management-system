"""附件：合同、估值单等文件挂在关系上，带哈希和上传人。"""

from __future__ import annotations

import base64
import hashlib
import sqlite3
from datetime import datetime

MAX_BYTES = 5 * 1024 * 1024
CATEGORIES = {"memo": "指定备忘录", "contract": "合同", "valuation": "估值单", "other": "其他"}


def add(conn: sqlite3.Connection, object_type: str, object_id: str, filename: str,
        content_type: str, content_base64: str, user: dict,
        category: str = "other", is_final: bool = False) -> dict:
    from . import audit

    if object_type != "relation":
        raise ValueError("目前只支持挂在套期关系上")
    if not filename:
        raise ValueError("文件名不能为空")
    if category not in CATEGORIES:
        raise ValueError("文档分类不合法")
    if conn.execute("SELECT 1 FROM hedge_relation WHERE id = ?", (object_id,)).fetchone() is None:
        raise ValueError("关系不存在")
    try:
        data = base64.b64decode(content_base64, validate=True)
    except Exception as exc:
        raise ValueError("附件内容不是合法 base64") from exc
    if not data:
        raise ValueError("附件为空")
    if len(data) > MAX_BYTES:
        raise ValueError("附件不能超过 5 MB")

    attachment_id = f"ATT-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    digest = hashlib.sha256(data).hexdigest()
    version = conn.execute(
        "SELECT COALESCE(MAX(version), 0) + 1 FROM attachment WHERE object_id = ? AND category = ?",
        (object_id, category),
    ).fetchone()[0]
    if is_final:
        conn.execute(
            "UPDATE attachment SET is_final = 0 WHERE object_id = ? AND category = ?",
            (object_id, category),
        )
    conn.execute(
        """INSERT INTO attachment
           (id, object_type, object_id, filename, category, version, is_final,
            content_type, size, sha256, uploaded_by, data)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (attachment_id, object_type, object_id, filename, category, version,
         1 if is_final else 0, content_type or "application/octet-stream",
         len(data), digest, user["name"], data),
    )
    audit.append(conn, user["name"], "上传附件", "relation", object_id,
                 f"{CATEGORIES[category]} v{version} {filename}（{len(data)} 字节，{digest[:12]}）")
    conn.commit()
    return {"id": attachment_id, "filename": filename, "size": len(data), "sha256": digest,
            "category": category, "version": version, "isFinal": is_final}


def list_for(conn: sqlite3.Connection, object_type: str, object_id: str) -> list[dict]:
    rows = conn.execute(
        """SELECT id, filename, category, version, is_final, content_type, size, uploaded_by, created_at
           FROM attachment WHERE object_type = ? AND object_id = ?
           ORDER BY is_final DESC, created_at DESC""",
        (object_type, object_id),
    ).fetchall()
    return [
        {"id": r["id"], "filename": r["filename"], "category": r["category"],
         "categoryLabel": CATEGORIES.get(r["category"], r["category"]),
         "version": r["version"], "isFinal": bool(r["is_final"]),
         "contentType": r["content_type"], "size": r["size"],
         "uploadedBy": r["uploaded_by"], "createdAt": r["created_at"]}
        for r in rows
    ]


def set_final(conn: sqlite3.Connection, attachment_id: str, user: dict) -> dict:
    from . import audit

    row = conn.execute("SELECT * FROM attachment WHERE id = ?", (attachment_id,)).fetchone()
    if row is None:
        raise KeyError(attachment_id)
    conn.execute(
        "UPDATE attachment SET is_final = 0 WHERE object_id = ? AND category = ?",
        (row["object_id"], row["category"]),
    )
    conn.execute("UPDATE attachment SET is_final = 1 WHERE id = ?", (attachment_id,))
    audit.append(conn, user["name"], "标记最终版", "relation", row["object_id"],
                 f"{row['filename']} v{row['version']}")
    conn.commit()
    return {"id": attachment_id, "isFinal": True}


def get(conn: sqlite3.Connection, attachment_id: str) -> dict:
    row = conn.execute("SELECT * FROM attachment WHERE id = ?", (attachment_id,)).fetchone()
    if row is None:
        raise KeyError(attachment_id)
    return {"filename": row["filename"], "contentType": row["content_type"], "data": row["data"]}
