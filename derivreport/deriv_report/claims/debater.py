"""claims/debater.py：N3 正反辩论（LLM 优先，确定性兜底）。

铁律继承自 N2：
- 禁止输出具体数值（只允许占位符）；
- 每轮发言必须引用至少 1 个上游锚点；
- 素材限于写作指南封闭边界，不引入外部信息。

裁决由**代码**汇总（node3-debate.md §4 / prompt-templates.md §3.3），不是 LLM 说了算。
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, Field

from ..config import settings
from ..store.mongo import get_db

Verdict = Literal["SUPPORT", "CHALLENGE", "FAIL"]
#: 质疑分量：FATAL=主张不成立；MATERIAL=关键薄弱点；MINOR=补充性意见（不计入裁决）
Impact = Literal["FATAL", "MATERIAL", "MINOR"]

SYSTEM_PROMPT = """你是 DerivReport Agent 辩论节点的**记录器**，负责生成正反两方的结构化辩论记录。

【铁律】
1. 绝对禁止输出任何具体数值；数值位置只能使用占位符（{{mr:...}} / {{case:...}} / {{path:...}}）。
2. 每一轮发言必须引用至少 1 个上游锚点，且只能引用给定素材中存在的锚点。
3. 素材仅限给定字段目录与锚点清单，不得引入外部信息、不得虚构事实。
4. 正方只论证设计合理性与效果预期；反方只攻击薄弱点、模型局限与极端风险。
5. 你只负责记录双方论点与逐轮判定，最终裁决由程序汇总。

【质疑分量（impact）—— 必须逐轮标注】
- FATAL：现有证据下主张不成立（自相矛盾、与锚点相反、关键前提缺失）。
- MATERIAL：存在实质薄弱点（关键情景未覆盖、迁移性越界、失效条件未检验），但不推翻主张。
- MINOR：补充性建议（"未量化""未给阈值""可进一步说明"），不影响主张成立。

反方只有在能指出**具体条件 + 锚点支撑**的实质缺陷时才可用 MATERIAL / FATAL；
泛泛的"缺少量化"一律 MINOR。找不到实质缺陷时，反方必须给 SUPPORT。

【输出】对每个 claim 给出 2 轮正方 + 2 轮反方（round 1/2），每条含：
  point（一句话论点）、anchors（锚点列表）、verdict（SUPPORT/CHALLENGE/FAIL）、
  impact（FATAL/MATERIAL/MINOR）、reason（一句话理由）。
"""


class DebateTurn(BaseModel):
    round: int
    side: Literal["pro", "con"]
    point: str
    anchors: list[str] = Field(default_factory=list)
    verdict: Verdict = "SUPPORT"
    impact: Impact = "MINOR"
    reason: str = ""


class DebateResult(BaseModel):
    claim_id: str
    verdict: Verdict = "SUPPORT"
    reason: str = ""
    turns: list[DebateTurn] = Field(default_factory=list)


class DebateBatch(BaseModel):
    results: list[DebateResult]


# ---------------------------------------------------------------------------
# 裁决（代码执行）
# ---------------------------------------------------------------------------


def aggregate_verdict(turns: list[dict]) -> str:
    """代码汇总裁决（只采信"有分量"的质疑）：

    1. 任一方 FAIL → FAIL；
    2. 存在 CHALLENGE 且 impact ∈ {FATAL, MATERIAL} → CHALLENGE；
    3. 只有 MINOR 质疑 → SUPPORT（补充性意见不改变主张成立性）。
    """
    verdicts = [t.get("verdict") for t in turns]
    if "FAIL" in verdicts:
        return "FAIL"
    material = [
        t
        for t in turns
        if t.get("verdict") == "CHALLENGE" and (t.get("impact") or "MINOR") in ("FATAL", "MATERIAL")
    ]
    if material:
        return "CHALLENGE"
    return "SUPPORT" if verdicts else "CHALLENGE"


# ---------------------------------------------------------------------------
# 确定性兜底（无 API key / LLM 失败时）
# ---------------------------------------------------------------------------

_ABSOLUTE_WORDS = ("必然", "一定", "确保", "完全", "绝对", "毫无疑问", "彻底", "绝不会")
_THIN_SECTIONS = ("S06", "S11")  # 匹配性论证 / 对冲失效情景：单锚点支撑偏薄


def _fallback_turns(claim: dict) -> list[dict]:
    claim_id = claim.get("claim_id", "")
    text = claim.get("claim_text", "") or ""
    anchors = list(claim.get("anchor_refs") or [])
    section = claim.get("section_id", "")

    if not anchors:
        pro_verdict, pro_reason, pro_impact = "FAIL", "无可引用锚点，无法支撑主张", "FATAL"
    else:
        pro_verdict, pro_reason, pro_impact = (
            "SUPPORT",
            f"引用 {len(anchors)} 个上游锚点可支撑主张",
            "MINOR",
        )

    if not anchors:
        con_verdict, con_reason, con_impact = "FAIL", "缺乏锚点，证据不足", "FATAL"
    elif len(anchors) == 1 and section in _THIN_SECTIONS:
        con_verdict, con_reason, con_impact = "CHALLENGE", "单一锚点支撑该章结论偏薄", "MATERIAL"
    elif any(word in text for word in _ABSOLUTE_WORDS):
        con_verdict, con_reason, con_impact = "CHALLENGE", "存在绝对化措辞，需限定适用边界", "MATERIAL"
    else:
        con_verdict, con_reason, con_impact = "SUPPORT", "未发现明显薄弱点", "MINOR"

    return [
        {
            "round": 1,
            "side": "pro",
            "point": "方案与该风险敞口匹配",
            "anchors": anchors[:2],
            "verdict": pro_verdict,
            "impact": pro_impact,
            "reason": pro_reason,
        },
        {
            "round": 1,
            "side": "con",
            "point": "检验证据充分性与适用边界",
            "anchors": anchors[:2],
            "verdict": con_verdict,
            "impact": con_impact,
            "reason": con_reason,
        },
    ]


def debate_fallback(candidates: list[dict]) -> list[dict]:
    """确定性辩论：规则表驱动，保证离线可跑、可复现。"""
    results = []
    for claim in candidates:
        turns = _fallback_turns(claim)
        results.append(
            {
                "claim_id": claim.get("claim_id", ""),
                "turns": turns,
                "verdict": aggregate_verdict(turns),
                "reason": next((t["reason"] for t in turns if t["verdict"] != "SUPPORT"), ""),
                "engine": "fallback",
            }
        )
    return results


# ---------------------------------------------------------------------------
# LLM 通道
# ---------------------------------------------------------------------------


def _build_prompt(candidates: list[dict], catalog: dict | None) -> str:
    payload = [
        {
            "claim_id": c.get("claim_id"),
            "section_id": c.get("section_id"),
            "claim_type": c.get("claim_type"),
            "criticality": c.get("criticality"),
            "claim_text": c.get("claim_text"),
            "anchor_refs": c.get("anchor_refs") or [],
        }
        for c in candidates
    ]
    return (
        "待辩论主张（JSON）：\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
        + "\n\n可用锚点目录（只能引用其中存在的锚点）：\n"
        + json.dumps(catalog or {}, ensure_ascii=False)
        + "\n\n请输出结构化辩论记录（每个主张 2 轮正方 + 2 轮反方）。"
    )


#: 辩论记录 schema / prompt 版本：变更时必须让缓存失效
DEBATE_SCHEMA_VERSION = "n3-debate-v2"
#: 单次 LLM 调用的主张条数（8 条 × 4 轮会超出 max_tokens 被截断）
BATCH_SIZE = 4

_LAST_ERROR = ""


def last_error() -> str:
    """最近一次 LLM 失败原因（供 trace / 排查；不影响兜底逻辑）。"""
    return _LAST_ERROR


def _chunks(items: list[dict], size: int) -> list[list[dict]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def debate_with_llm(
    candidates: list[dict],
    catalog: dict | None = None,
    max_retries: int = 2,
    task_id: str = "",
    api_key: str | None = None,
) -> list[dict] | None:
    """分批调用 DeepSeek；任一批失败即整体返回 None（由节点走确定性兜底）。"""
    global _LAST_ERROR
    api_key = settings.DEEPSEEK_API_KEY if api_key is None else api_key
    if not candidates or not api_key:
        return None

    results: list[dict] = []
    for chunk in _chunks(candidates, BATCH_SIZE):
        batch = _debate_batch(chunk, catalog, max_retries, task_id=task_id, api_key=api_key)
        if batch is None:
            return None
        results.extend(batch)
    return results


def _debate_batch(
    candidates: list[dict], catalog: dict | None, max_retries: int, *, task_id: str = "", api_key: str | None = None
) -> list[dict] | None:
    global _LAST_ERROR
    try:
        from langchain_core.messages import HumanMessage, SystemMessage
        from langchain_deepseek import ChatDeepSeek
    except Exception as exc:  # 依赖缺失时静默降级
        _LAST_ERROR = f"import: {exc}"
        return None

    model = ChatDeepSeek(
        model=settings.DEEPSEEK_MODEL,
        base_url=settings.DEEPSEEK_BASE_URL,
        api_key=api_key if api_key is not None else settings.DEEPSEEK_API_KEY,
        timeout=settings.DEEPSEEK_TIMEOUT,
        max_tokens=settings.DEBATE_MAX_TOKENS,
    )
    structured = model.with_structured_output(DebateBatch, include_raw=True)
    prompt = _build_prompt(candidates, catalog)

    cache_key = hashlib.sha256(
        f"{settings.DEEPSEEK_MODEL}:{DEBATE_SCHEMA_VERSION}:{prompt}".encode("utf-8")
    ).hexdigest()
    cache = get_db()["dr_llm_cache"]
    cached = cache.find_one({"prompt_hash": cache_key})
    if cached and cached.get("results"):
        from ..store.llm_calls import record as record_call

        record_call(
            task_id,
            "n3",
            model=settings.DEEPSEEK_MODEL,
            prompt_version=DEBATE_SCHEMA_VERSION,
            cached=True,
        )
        return cached["results"]

    messages = [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)]
    for _ in range(max_retries + 1):
        import time

        started = time.perf_counter()
        try:
            raw_result = structured.invoke(messages)
        except Exception as exc:
            _LAST_ERROR = f"{type(exc).__name__}: {str(exc)[:300]}"
            continue
        latency_ms = int((time.perf_counter() - started) * 1000)

        raw = raw_result.get("raw") if isinstance(raw_result, dict) else None
        batch = raw_result.get("parsed") if isinstance(raw_result, dict) else raw_result
        usage = getattr(raw, "usage_metadata", None) or {}
        try:
            from ..store.llm_calls import record as record_call

            record_call(
                task_id,
                "n3",
                model=settings.DEEPSEEK_MODEL,
                prompt_version=DEBATE_SCHEMA_VERSION,
                input_tokens=int(usage.get("input_tokens", 0) or 0),
                output_tokens=int(usage.get("output_tokens", 0) or 0),
                latency_ms=latency_ms,
            )
        except Exception:
            pass

        if batch is None or not batch.results:
            continue
        results = []
        for item in batch.results:
            turns = [t.model_dump() for t in item.turns]
            results.append(
                {
                    "claim_id": item.claim_id,
                    "turns": turns,
                    "verdict": aggregate_verdict(turns),
                    "reason": item.reason or "",
                    "engine": "llm",
                }
            )
        cache.update_one(
            {"prompt_hash": cache_key},
            {"$set": {"prompt_hash": cache_key, "model": settings.DEEPSEEK_MODEL, "results": results}},
            upsert=True,
        )
        return results
    return None
