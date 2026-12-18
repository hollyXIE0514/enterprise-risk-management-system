"""verify/semantic.py：引用语义核验（N5.5）。

对每条主张判断"是否能被它引用的锚点支持"：
- 证据包只含 claim 文本 + 锚点字段/取值 + 案例文本 + 事实文本；
- 输出 `SUPPORTED / WEAK / UNSUPPORTED` + 一句话理由；
- 结果只进核查空间，默认不阻断发布（`SEMANTIC_BLOCK_RATIO` 可配）。
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from ..config import settings
from ..contracts.logical import LogicalView
from ..quality.anchors import normalize_anchor
from ..render.placeholders import PlaceholderResolver
from ..store.mongo import get_db

SEMANTIC_VERSION = "n5-semantic-v1"

SYSTEM_PROMPT = """你是 DerivReport 的引用核验员。

【任务】判断每条「主张」是否能被它引用的上游锚点支持，而不是评判主张写得好不好。

【判定】
- SUPPORTED：引用的字段/事实/案例足以支撑主张的方向与因果。
- WEAK：方向大致相符，但证据只覆盖部分条件，或需要额外假设。
- UNSUPPORTED：证据与主张不符、引用答非所问，或关键结论没有任何依据。

【铁律】
1. 只依据给定证据，不得引入外部知识。
2. 理由用一句话，**不得出现任何具体数值**（不要复述 token 里的数字）。
3. 只输出结构化的 claim_id / verdict / reason。
"""


class SemanticItem(BaseModel):
    claim_id: str
    verdict: Literal["SUPPORTED", "WEAK", "UNSUPPORTED"] = "WEAK"
    reason: str = ""


class SemanticBatch(BaseModel):
    results: list[SemanticItem] = Field(default_factory=list)


def _clean_reason(text: str) -> str:
    """理由里禁止出现具体数值（与报告零数值口径一致）。"""
    return re.sub(r"\d+(?:\.\d+)?%?", "", text or "").replace("  ", " ").strip()


def _vm_text(value) -> str:
    """ValueWithMeta → 可读文本（证据里可以出现数值，理由里不允许）。"""
    if value is None:
        return ""
    try:
        return f"{value.value}{value.display_unit}"
    except Exception:
        return ""


def _evidence_items(claim: dict, resolver: PlaceholderResolver) -> list[dict]:
    items: list[dict] = []
    for ref in claim.get("anchor_refs") or []:
        ns, body = normalize_anchor(ref)
        if ns == "mr":
            run_id, _, field = body.partition(".")
            value = resolver.mr.get(run_id, {}).get(field)
            items.append(
                {
                    "ref": f"{run_id}.{field}",
                    "kind": "model_field",
                    "value": _vm_text(value),
                }
            )
        elif ns == "fact":
            fact = resolver.facts.get(body)
            if fact is not None:
                items.append(
                    {
                        "ref": body,
                        "kind": "company_fact",
                        "field": fact.field,
                        "period": fact.period,
                        "value": _vm_text(fact.value),
                    }
                )
            else:
                items.append({"ref": body, "kind": "company_fact"})
        elif ns == "case":
            case = resolver.cases.get(body.split(".")[0])
            if case is not None:
                items.append(
                    {
                        "ref": body,
                        "kind": "case",
                        "event": case.event_name,
                        "industry": case.industry,
                        "direction": case.shock_direction,
                        "outcome": case.outcome,
                    }
                )
            else:
                items.append({"ref": body, "kind": "case"})
        elif ns == "ctx":
            event = resolver.ctx.get(body.split(".")[0])
            items.append({"ref": body, "kind": "external", "title": getattr(event, "title", "")})
    return items


def build_payload(claims: list[dict], view: LogicalView) -> list[dict]:
    resolver = PlaceholderResolver(view)
    return [
        {
            "claim_id": claim.get("claim_id"),
            "section_id": claim.get("section_id"),
            "claim_text": claim.get("claim_text"),
            "evidence": _evidence_items(claim, resolver),
        }
        for claim in claims
    ]


def aggregate(results: list[dict]) -> dict:
    total = len(results)
    counts = {"SUPPORTED": 0, "WEAK": 0, "UNSUPPORTED": 0}
    for item in results:
        verdict = str(item.get("verdict") or "WEAK").upper()
        if verdict not in counts:
            verdict = "WEAK"
        counts[verdict] += 1
    unsupported = counts["UNSUPPORTED"]
    return {
        "engine": "llm",
        "total": total,
        "supported": counts["SUPPORTED"],
        "weak": counts["WEAK"],
        "unsupported": unsupported,
        "unsupported_ratio": round(unsupported / total, 4) if total else 0.0,
        "results": results,
    }


def verify_claims(
    claims: list[dict],
    view: LogicalView,
    *,
    task_id: str = "",
    batch_size: int | None = None,
    api_key: str | None = None,
) -> dict:
    """批量语义核验；无 key / 失败返回 skipped。"""
    api_key = settings.DEEPSEEK_API_KEY if api_key is None else api_key
    if not claims or not api_key:
        return {"engine": "skipped", "total": 0, "results": []}

    try:
        from langchain_core.messages import HumanMessage, SystemMessage
        from langchain_deepseek import ChatDeepSeek
    except Exception:
        return {"engine": "skipped", "total": 0, "results": []}

    model = ChatDeepSeek(
        model=settings.DEEPSEEK_MODEL,
        base_url=settings.DEEPSEEK_BASE_URL,
        api_key=api_key,
        timeout=settings.DEEPSEEK_TIMEOUT,
        max_tokens=settings.SEMANTIC_MAX_TOKENS,
    )
    structured = model.with_structured_output(SemanticBatch, include_raw=True)
    batch_size = batch_size or settings.SEMANTIC_BATCH
    payload = build_payload(claims, view)
    cache = get_db()["dr_llm_cache"]

    results: list[dict] = []
    for start in range(0, len(payload), batch_size):
        chunk = payload[start : start + batch_size]
        prompt = (
            "请逐条核验下列主张是否被其证据支持：\n"
            + json.dumps(chunk, ensure_ascii=False, indent=2)
        )
        key = hashlib.sha256(
            f"{settings.DEEPSEEK_MODEL}:{SEMANTIC_VERSION}:{prompt}".encode("utf-8")
        ).hexdigest()
        cached = cache.find_one({"prompt_hash": key})
        if cached and cached.get("results"):
            results.extend(cached["results"])
            continue

        messages = [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)]
        batch_results: list[dict] = []
        for _ in range(2):
            try:
                raw_result = structured.invoke(messages)
            except Exception:
                continue
            raw = raw_result.get("raw") if isinstance(raw_result, dict) else None
            batch = raw_result.get("parsed") if isinstance(raw_result, dict) else raw_result
            usage = getattr(raw, "usage_metadata", None) or {}
            try:
                from ..store.llm_calls import record as record_call

                record_call(
                    task_id,
                    "n5",
                    model=settings.DEEPSEEK_MODEL,
                    prompt_version=SEMANTIC_VERSION,
                    input_tokens=int(usage.get("input_tokens", 0) or 0),
                    output_tokens=int(usage.get("output_tokens", 0) or 0),
                )
            except Exception:
                pass
            if batch is None or not batch.results:
                continue
            batch_results = [
                {
                    "claim_id": item.claim_id,
                    "verdict": item.verdict,
                    "reason": _clean_reason(item.reason),
                }
                for item in batch.results
            ]
            break
        if batch_results:
            cache.update_one(
                {"prompt_hash": key},
                {
                    "$set": {
                        "prompt_hash": key,
                        "model": settings.DEEPSEEK_MODEL,
                        "results": batch_results,
                    }
                },
                upsert=True,
            )
            results.extend(batch_results)

    if not results:
        return {"engine": "skipped", "total": 0, "results": []}
    return aggregate(results)
