"""store/audit_package.py：给下游基座的"交接包"（签名 JSON）。

用途：套保会计审计在报告之后执行，需要**机器可读**的完整依据：
报告结构（Document Model）、数据表、主张与溯源、核查摘要、哈希、签批、放行记录。

约定：
- 包内 `package_sha256` = 除该字段外全部内容的规范化 JSON 的 SHA-256；
- 落盘 `data/reports/<task>/final/audit-package.json`，同时 upsert 到 `dr_audit_packages`。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .indexes import COLLECTIONS
from .mongo import get_db

SCHEMA = "derivreport.audit-package/v1"


def canonical_hash(payload: dict) -> str:
    """规范化 JSON 哈希（键排序、紧凑分隔、保留中文）。"""
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def build_package(
    *,
    task_id: str,
    report_version: str,
    doc: dict,
    data: dict,
    claims: list[dict],
    snapshot: dict,
    signature: Optional[dict] = None,
    release_override: Optional[dict] = None,
    sources: Optional[dict] = None,
) -> dict:
    """组装交接包（不含 package_sha256，由 finalize 补）。"""
    guard = snapshot.get("guard") or {}
    anchors = snapshot.get("anchors") or {}
    debate = snapshot.get("debate") or {}

    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "package_id": f"PKG-{task_id}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "task_id": task_id,
        "report_version": report_version,
        "hashes": dict(snapshot.get("hashes") or {}),
        "signature": signature or snapshot.get("signature") or {},
        "release_override": release_override or None,
        "verification": {
            "ok": guard.get("ok"),
            "blocking": guard.get("blocking", 0),
            "warnings": guard.get("warnings", 0),
            "by_rule": guard.get("by_rule", {}),
            "findings": guard.get("findings", []),
            "anchors": anchors,
            "debate_summary": debate.get("summary", {}),
            "removed_claims": snapshot.get("removed_claims", []),
            "counts": snapshot.get("counts", {}),
        },
        "document": doc,
        "data": data,
        "claims": claims,
        "sources": sources or {},
    }
    payload["package_sha256"] = canonical_hash(payload)
    return payload


def verify_package(package: dict) -> bool:
    """校验包内哈希（下游基座可直接复用）。"""
    body = {k: v for k, v in package.items() if k != "package_sha256"}
    return canonical_hash(body) == package.get("package_sha256")


def save_package(package: dict, path: Path | str | None = None, *, file_only: bool = False) -> Path:
    """落盘 + upsert 到 Mongo。"""
    package_path = Path(path) if path else None
    if package_path is not None:
        package_path.parent.mkdir(parents=True, exist_ok=True)
        package_path.write_text(
            json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    if file_only:
        if package_path is None:
            raise ValueError("离线保存需要提供审计包路径")
        return package_path
    db = get_db()
    stored = dict(package)
    stored.pop("_id", None)
    db[COLLECTIONS["audit_packages"]].update_one(
        {
            "task_id": package["task_id"],
            "report_version": package.get("report_version", "1.0.0"),
        },
        {"$set": stored},
        upsert=True,
    )
    return package_path or Path("")


def load_package(task_id: str, version: str | None = None) -> Optional[dict]:
    coll = get_db()[COLLECTIONS["audit_packages"]]
    if version:
        doc = coll.find_one({"task_id": task_id, "report_version": version})
    else:
        rows = list(coll.find({"task_id": task_id}).sort("created_at", -1).limit(1))
        doc = rows[0] if rows else None
    if doc:
        doc.pop("_id", None)
    return doc
