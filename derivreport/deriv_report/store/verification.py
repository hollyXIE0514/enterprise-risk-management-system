"""store/verification.py：核查空间（报告之外的核验留痕）。

设计原则（v7）：
- 核查结果**不进报告**，只落 `dr_verifications` 并在 Web 核查中心展示；
- 每条快照 = 一次出件的核验画像：守卫 E01–E14、锚点账本、辩论记录、
  被移除主张、溯源、哈希、签批、页码映射；
- 按 (task_id, stage) 覆盖保存，stage ∈ {draft, final}。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from ..contracts.doc_model import DocModel
from ..contracts.logical import LogicalView
from ..quality.anchors import anchor_stats
from ..quality.prose import prose_violations, score_claim
from ..rules.edit_guard import check_document
from .indexes import COLLECTIONS
from .mongo import get_db


def _finding_dict(finding) -> dict:
    return {
        "rule": finding.rule,
        "level": finding.level,
        "message": finding.message,
        "block_id": finding.block_id,
        "claim_id": finding.claim_id,
        "hint": finding.hint,
    }


def _cost_summary(task_id: str) -> dict:
    """token / 成本摘要（读取 dr_llm_calls；失败返回空）。"""
    try:
        from .llm_calls import summarize

        return summarize(task_id)
    except Exception:
        return {}


def build_snapshot(
    *,
    task_id: str,
    stage: str,
    report_version: str,
    claims: list[dict],
    doc: DocModel,
    data: dict,
    view: LogicalView,
    hashes: Optional[dict] = None,
    signature: Optional[dict] = None,
    debate_records: Optional[list[dict]] = None,
    debate_summary: Optional[dict] = None,
    removed_claims: Optional[list[dict]] = None,
    page_map: Optional[dict] = None,
    release_override: Optional[dict] = None,
    cost: Optional[dict] = None,
) -> dict:
    """组装一次出件的核验快照（纯函数，不写库）。"""
    report = check_document(doc, claims, data, publish=stage == "final")
    findings = [_finding_dict(f) for f in report.findings]
    by_rule: dict[str, int] = {}
    for item in findings:
        by_rule[item["rule"]] = by_rule.get(item["rule"], 0) + 1

    block_counts: dict[str, int] = {}
    for block in doc.blocks:
        block_counts[block.type] = block_counts.get(block.type, 0) + 1

    provenance = [
        {
            "claim_id": claim.get("claim_id"),
            "section_id": claim.get("section_id"),
            "claim_type": claim.get("claim_type"),
            "refs": list(claim.get("anchor_refs") or []),
        }
        for claim in claims
    ]

    # 语言质量（只进核查空间，不进报告）
    prose_issues = prose_violations(claims)
    prose_scores = [
        score_claim(claim.get("claim_text", ""), role=claim.get("role", "body"))["score"]
        for claim in claims
    ]
    prose_summary = {
        "count": len(prose_issues),
        "avg_score": round(sum(prose_scores) / len(prose_scores), 1) if prose_scores else 0.0,
        "issues": prose_issues[:20],
    }

    return {
        "task_id": task_id,
        "stage": stage,
        "report_version": report_version,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "hashes": dict(hashes or {}),
        "signature": signature,
        "guard": {
            "ok": not any(f["level"] == "BLOCKING" for f in findings),
            "blocking": sum(1 for f in findings if f["level"] == "BLOCKING"),
            "warnings": sum(1 for f in findings if f["level"] != "BLOCKING"),
            "by_rule": by_rule,
            "findings": findings,
        },
        "anchors": anchor_stats(claims, view),
        "debate": {
            "summary": debate_summary or {},
            "records": debate_records or [],
        },
        "removed_claims": removed_claims or [],
        "release_override": release_override or None,
        "provenance": provenance,
        "prose": prose_summary,
        "cost": cost or {},
        "page_map": page_map or {},
        "counts": {
            "claims": len(claims),
            "blocks": len(doc.blocks),
            "chapters": block_counts.get("chapter", 0),
            "paragraphs": block_counts.get("paragraph", 0),
            "tables": block_counts.get("table", 0),
            "figures": block_counts.get("figure", 0),
        },
    }


def save_snapshot(snapshot: dict) -> None:
    """按 (task_id, report_version, stage) 覆盖保存。"""
    db = get_db()
    coll = db[COLLECTIONS["verifications"]]
    coll.update_one(
        {
            "task_id": snapshot["task_id"],
            "stage": snapshot["stage"],
            "report_version": snapshot.get("report_version", "1.0.0"),
        },
        {"$set": snapshot},
        upsert=True,
    )


def load_snapshot(
    task_id: str, stage: str | None = None, version: str | None = None
) -> Optional[dict]:
    """读取快照；不指定版本时取最新；不指定 stage 时优先 final，其次 draft。"""
    db = get_db()
    coll = db[COLLECTIONS["verifications"]]
    base: dict = {"task_id": task_id}
    if version:
        base["report_version"] = version
    if stage:
        doc = coll.find_one({**base, "stage": stage}, sort=[("created_at", -1)])
    else:
        doc = coll.find_one({**base, "stage": "final"}, sort=[("created_at", -1)]) or coll.find_one(
            {**base, "stage": "draft"}, sort=[("created_at", -1)]
        )
    if doc:
        doc.pop("_id", None)
    return doc


def save_for_state(
    state: dict,
    *,
    stage: str,
    doc: DocModel,
    data: dict,
    view: LogicalView,
    hashes: Optional[dict] = None,
    signature: Optional[dict] = None,
    page_map: Optional[dict] = None,
) -> dict:
    """节点内调用：从图状态取核查素材并落库，返回快照（失败不抛出）。"""
    from ..graph.state import live_record
    live = live_record(state)
    snapshot = build_snapshot(
        task_id=state.get("task_id", ""),
        stage=stage,
        report_version=str((signature or {}).get("report_version", "1.0.0")),
        claims=state.get("claims") or [],
        doc=doc,
        data=data,
        view=view,
        hashes=hashes,
        signature=signature,
        debate_records=state.get("debate_records") or [],
        debate_summary=state.get("debate_summary") or {},
        removed_claims=state.get("removed_claims") or [],
        page_map=page_map,
        release_override=state.get("release_override") or {},
        cost={} if (state.get("local_simulation") and not state.get("research_ai") and not live)
        else _cost_summary(state.get("task_id", "")),
    )
    if live:
        snapshot["online_usage"] = live["usage"]
    snapshot["autofixed"] = list(state.get("claims_autofixed") or [])
    snapshot["semantic"] = state.get("semantic") or {}
    if state.get("local_simulation") and not state.get("workspace_copy"):
        import json
        from pathlib import Path
        Path(f"verification-{stage}.json").write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
    else:
        save_snapshot(snapshot)
    return snapshot


def to_summary(snapshot: dict) -> dict[str, Any]:
    """列表页/概览用的轻量摘要。"""
    return {
        "task_id": snapshot.get("task_id"),
        "stage": snapshot.get("stage"),
        "report_version": snapshot.get("report_version"),
        "created_at": snapshot.get("created_at"),
        "ok": (snapshot.get("guard") or {}).get("ok"),
        "blocking": (snapshot.get("guard") or {}).get("blocking"),
        "anchor_rate": (snapshot.get("anchors") or {}).get("rate"),
        "removed": len(snapshot.get("removed_claims") or []),
        "counts": snapshot.get("counts") or {},
    }
