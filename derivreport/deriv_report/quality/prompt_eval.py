"""quality/prompt_eval.py：prompt 迭代的效果对比（纯函数）。

每次生成产生一条 run 记录（指标 + 成本 + 语义核验），
`diff_runs` 给出与上一条相比的变化，用于判断"这版 prompt 是否更好"。
"""

from __future__ import annotations

from typing import Optional


def summarize_run(
    metrics: dict,
    *,
    prose_avg: Optional[float] = None,
    semantic: Optional[dict] = None,
    cost: Optional[dict] = None,
    prompt_version: str = "",
) -> dict:
    return {
        "prompt_version": prompt_version,
        "claims": metrics.get("count", 0),
        "sections": len(metrics.get("sections_covered") or []),
        "anchor_rate": metrics.get("anchor_rate", 0.0),
        "literal_numbers": metrics.get("literal_number_count", 0),
        "avg_length": metrics.get("length_avg", 0.0),
        "prose_avg": prose_avg if prose_avg is not None else 0.0,
        "unsupported_ratio": (semantic or {}).get("unsupported_ratio", 0.0),
        "total_tokens": (cost or {}).get("total_tokens", 0),
        "cost_yuan": (cost or {}).get("estimated_cost", 0.0),
    }


def diff_runs(base: dict, current: dict) -> list[dict]:
    """返回指标变化列表；`better` 表示方向是否改善（None 表示不含好坏）。"""
    specs = [
        ("claims", "主张数", True),
        ("sections", "章节覆盖", True),
        ("anchor_rate", "锚点率", True),
        ("literal_numbers", "裸数字", False),
        ("avg_length", "平均长度", True),
        ("prose_avg", "语言质量分", True),
        ("unsupported_ratio", "不支持占比", False),
        ("total_tokens", "Token 消耗", False),
        ("cost_yuan", "成本（元）", False),
    ]
    diffs: list[dict] = []
    for key, label, higher_is_better in specs:
        before = base.get(key, 0) or 0
        after = current.get(key, 0) or 0
        delta = round(after - before, 4) if isinstance(after, (int, float)) else 0
        if delta == 0:
            better = None
        else:
            better = (delta > 0) if higher_is_better else (delta < 0)
        diffs.append(
            {
                "key": key,
                "label": label,
                "before": before,
                "after": after,
                "delta": delta,
                "better": better,
            }
        )
    return diffs


def format_diff(diffs: list[dict]) -> str:
    lines = []
    for item in diffs:
        mark = "→" if item["better"] is None else ("↑" if item["better"] else "↓")
        lines.append(
            f"{mark} {item['label']}: {item['before']} → {item['after']} ({item['delta']:+})"
        )
    return "\n".join(lines)
