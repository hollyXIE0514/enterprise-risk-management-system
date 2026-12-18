"""store/llm_calls.py：LLM 调用计量（token / 延迟 / 缓存命中）。

用于：核查空间的成本摘要、`/metrics`、单任务 token 预算闸。
"""

from __future__ import annotations

from datetime import datetime, timezone

from ..config import settings
from .indexes import COLLECTIONS
from .mongo import get_db


def _coll():
    return get_db()[COLLECTIONS["llm_calls"]]


def record(
    task_id: str,
    node: str,
    *,
    chapter: str = "",
    model: str = "",
    prompt_version: str = "",
    input_tokens: int = 0,
    output_tokens: int = 0,
    latency_ms: int = 0,
    cached: bool = False,
) -> None:
    """记录一次调用（失败不抛出）。"""
    try:
        _coll().insert_one(
            {
                "task_id": task_id,
                "node": node,
                "chapter": chapter,
                "model": model,
                "prompt_version": prompt_version,
                "input_tokens": int(input_tokens or 0),
                "output_tokens": int(output_tokens or 0),
                "latency_ms": int(latency_ms or 0),
                "cached": bool(cached),
                "at": datetime.now(timezone.utc),
            }
        )
    except Exception:
        pass


def estimate_cost(input_tokens: int, output_tokens: int) -> float:
    price_in = settings.PRICE_INPUT_PER_M
    price_out = settings.PRICE_OUTPUT_PER_M
    return round(input_tokens / 1_000_000 * price_in + output_tokens / 1_000_000 * price_out, 6)


def summarize(task_id: str) -> dict:
    """按任务汇总 token / 成本 / 缓存命中。"""
    rows = list(
        _coll().find(
            {"task_id": task_id},
            {"input_tokens": 1, "output_tokens": 1, "cached": 1, "node": 1, "latency_ms": 1},
        )
    )
    input_tokens = sum(int(r.get("input_tokens", 0)) for r in rows)
    output_tokens = sum(int(r.get("output_tokens", 0)) for r in rows)
    calls = len(rows)
    cached = sum(1 for r in rows if r.get("cached"))
    by_node: dict[str, int] = {}
    for row in rows:
        node = row.get("node", "unknown")
        by_node[node] = by_node.get(node, 0) + int(row.get("input_tokens", 0)) + int(
            row.get("output_tokens", 0)
        )
    return {
        "calls": calls,
        "cached_calls": cached,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "estimated_cost": estimate_cost(input_tokens, output_tokens),
        "by_node": by_node,
    }


def total_tokens(task_id: str) -> int:
    return summarize(task_id)["total_tokens"]


def over_budget(task_id: str) -> bool:
    """超过单任务 token 预算（0 = 不限）。"""
    limit = settings.MAX_TOKENS_PER_TASK
    if not limit:
        return False
    return total_tokens(task_id) >= limit
