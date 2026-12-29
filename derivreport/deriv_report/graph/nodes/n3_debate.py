"""N3：正反辩论（spec: deriv-report/references/node3-debate.md）。

职责：对高风险主张做正反检验，防止单向收益叙事。
- 遴选：S06 / S11 全部主张 + BLOCKING 的效果与解读类主张（上限可配）；
- 辩论：LLM 优先（结构化输出），无 key 或失败走确定性兜底；
- 裁决：**代码汇总**（任一方 FAIL → FAIL；有 CHALLENGE → CHALLENGE；否则 SUPPORT）；
- 落地：FAIL 移出正文并进入已移除清单（透明披露），CHALLENGE 加"需注意"标注。
"""

from __future__ import annotations

from ...claims.debater import (
    aggregate_verdict,
    debate_fallback,
    debate_with_llm,
)
from ...config import settings
from ...quality.anchors import anchor_ok, build_catalog, path_ids as anchor_path_ids
from ...render.placeholders import PlaceholderResolver
from ..state import ReportState, get_view

#: report_type 开关矩阵（PRICING_ANALYSIS 默认关，可由 state.debate_enabled 显式开启）
DEBATE_ON = {"HEDGE_STRATEGY_EVAL", "RISK_MGMT_PLAN", "STRESS_TEST"}
PRIORITY_SECTIONS = ("S06", "S11")
DEBATE_TYPES = ("MODEL_RESULT", "MODEL_INTERPRETATION")


def select_candidates(claims: list[dict], limit: int) -> list[dict]:
    """优先 S06/S11，其次 BLOCKING 的效果/解读类；去重保序。"""
    picked: list[dict] = []
    seen: set[str] = set()

    def add(claim: dict) -> None:
        cid = claim.get("claim_id")
        if not cid or cid in seen or claim.get("claim_type") == "DISCLAIMER":
            return
        seen.add(cid)
        picked.append(claim)

    for claim in claims:
        if claim.get("section_id") in PRIORITY_SECTIONS:
            add(claim)

    for claim in claims:
        if claim.get("criticality") == "BLOCKING" and claim.get("claim_type") in DEBATE_TYPES:
            add(claim)

    return picked[:limit]


def _anchor_catalog(view) -> dict:
    return build_catalog(view)


def _validate_turns(turns: list[dict], resolver: PlaceholderResolver, paths: set[str]) -> list[dict]:
    """锚点校验：

    - 引用了不存在的锚点 → 证据不实，降为 CHALLENGE 且 impact=MATERIAL；
    - 完全没引锚点 → 该轮不具证据分量，impact 降为 MINOR（不改变主张成立性）。
    """
    fixed: list[dict] = []
    for turn in turns:
        anchors = [str(a) for a in (turn.get("anchors") or []) if str(a).strip()]
        item = dict(turn)

        if not anchors:
            item["impact"] = "MINOR"
            reason = item.get("reason") or ""
            item["reason"] = (reason + "；" if reason else "") + "无锚点，该轮不计入裁决"
            fixed.append(item)
            continue

        bad = [a for a in anchors if not anchor_ok(a, resolver, paths)]
        if bad:
            item["verdict"] = "CHALLENGE"
            item["impact"] = "MATERIAL"
            reason = item.get("reason") or ""
            item["reason"] = (reason + "；" if reason else "") + f"锚点不可解析：{bad}"
        elif not item.get("impact"):
            item["impact"] = "MINOR"
        fixed.append(item)
    return fixed


def n3_debate(state: ReportState) -> dict:
    claims = list(state.get("claims") or [])
    report_type = state.get("report_type", "HEDGE_STRATEGY_EVAL")
    enabled = bool(state.get("debate_enabled")) or report_type in DEBATE_ON

    if not enabled:
        return {
            "debate_records": [],
            "debate_summary": {
                "enabled": False,
                "reason": f"N3 skipped (report_type={report_type}, default off)",
            },
        }

    limit = int(settings.DEBATE_MAX_CLAIMS)
    from ..state import live_record
    live = live_record(state)
    pool = [c for c in claims if c.get("research_ai")] if live else claims
    if live:
        limit = 8
    options = {}
    if state.get("research_ai"):
        from ...claims.research_ai import key_for_copy
        options["api_key"] = key_for_copy(state)
        pool = [c for c in claims if c.get("research_ai")]
    elif state.get("model_writing"):
        authored = [c for c in claims if c.get("research_ai")]
        if authored:
            pool = authored
    candidates = select_candidates(pool, limit)
    if not candidates:
        return {
            "debate_records": [],
            "debate_summary": {"enabled": True, "candidates": 0, "note": "无符合条件的主张"},
        }

    view = get_view(state)
    resolver = PlaceholderResolver(view)
    paths = anchor_path_ids(view)
    catalog = _anchor_catalog(view)

    from ..state import model_calls_allowed

    if live:
        results = live["debate"]
    elif model_calls_allowed(state):
        results = debate_with_llm(
            candidates, catalog, task_id=state.get("task_id", ""), **options
        ) or debate_fallback(candidates)
    else:
        # 离线/未获在线授权的任务显式走本地规则辩论，不触发任何模型调用
        results = debate_fallback(candidates)
    by_id = {r["claim_id"]: r for r in results}
    if live and set(by_id)!={c["claim_id"] for c in candidates}:
        raise ValueError("审核记录与本轮主张不一致")

    kept: list[dict] = []
    removed: list[dict] = list(state.get("removed_claims") or [])
    records: list[dict] = []
    counts = {"SUPPORT": 0, "CHALLENGE": 0, "FAIL": 0}

    for claim in claims:
        cid = claim.get("claim_id")
        result = by_id.get(cid)
        if result is None:
            kept.append(claim)
            continue

        turns = _validate_turns(result.get("turns") or [], resolver, paths)
        verdict = aggregate_verdict(turns)
        # 模型自报 verdict 不可信：以代码汇总为准
        result = {**result, "turns": turns, "verdict": verdict}
        if not result.get("reason"):
            result["reason"] = next(
                (t.get("reason", "") for t in turns if t.get("verdict") != "SUPPORT"), ""
            )
        counts[verdict] += 1
        records.append(
            {
                "claim_id": cid,
                "section_id": claim.get("section_id"),
                "verdict": verdict,
                "reason": result.get("reason", ""),
                "engine": result.get("engine", "fallback"),
                "turns": turns,
            }
        )

        if verdict == "FAIL":
            removed.append(
                {
                    "claim_id": cid,
                    "text": claim.get("claim_text", ""),
                    "reason": f"辩论裁决 FAIL：{result.get('reason', '证据不足')}",
                }
            )
            continue

        updated = dict(claim)
        updated["debate_verdict"] = verdict
        if verdict == "CHALLENGE":
            updated["debate_note"] = result.get("reason", "需注意：存在未消解疑点")
            updated["review_flag"] = "需注意"
        kept.append(updated)

    summary = {
        "enabled": True,
        "engine": records[0]["engine"] if records else "none",
        "candidates": len(candidates),
        "debated": len(records),
        "support": counts["SUPPORT"],
        "challenge": counts["CHALLENGE"],
        "fail": counts["FAIL"],
        "removed": len([r for r in records if r["verdict"] == "FAIL"]),
    }

    # 留痕：辩论过程落 dr_traces（不进报告、不进核查快照的主体）
    if records and (not state.get("local_simulation") or state.get("workspace_copy")):
        try:
            from ...store.traces import save_node_trace

            save_node_trace(
                state.get("task_id", ""),
                "n3_debate",
                {"summary": summary, "records": records},
            )
        except Exception:
            pass

    return {
        "claims": kept,
        "removed_claims": removed,
        "debate_records": records,
        "debate_summary": summary,
    }
