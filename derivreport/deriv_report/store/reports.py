"""store/reports.py：已发布报告记录（版本、幂等键、产物路径）。

`dr_reports` 唯一键 (task_id, report_version)，另按 content_signature 建普通索引，
用于"同内容重复发布 → 幂等返回"。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from .indexes import COLLECTIONS
from .mongo import get_db


def _coll():
    return get_db()[COLLECTIONS["reports"]]


def list_versions(task_id: str) -> list[str]:
    docs = _coll().find({"task_id": task_id}, {"report_version": 1, "_id": 0})
    return sorted({str(d.get("report_version")) for d in docs if d.get("report_version")})


def latest_version(task_id: str) -> Optional[str]:
    versions = list_versions(task_id)
    return versions[-1] if versions else None


def find_by_content(task_id: str, content_signature: str) -> Optional[dict]:
    doc = _coll().find_one(
        {"task_id": task_id, "content_signature": content_signature, "published": True}
    )
    if doc:
        doc.pop("_id", None)
    return doc


def previous_structure(task_id: str) -> Optional[str]:
    doc = (
        _coll()
        .find({"task_id": task_id, "published": True})
        .sort("created_at", -1)
        .limit(1)
    )
    rows = list(doc)
    if not rows:
        return None
    return rows[0].get("structure_signature")


def save_published(
    *,
    task_id: str,
    report_version: str,
    content_signature: str,
    structure_signature: str,
    output_paths: dict,
    signature: dict,
    pdf_sha256: str,
) -> None:
    _coll().update_one(
        {"task_id": task_id, "report_version": report_version},
        {
            "$set": {
                "task_id": task_id,
                "report_version": report_version,
                "report_id": f"RPT-{task_id}-v{report_version}",
                "content_signature": content_signature,
                "structure_signature": structure_signature,
                "output_paths": output_paths,
                "signature": signature,
                "pdf_sha256": pdf_sha256,
                "published": True,
                "created_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )
