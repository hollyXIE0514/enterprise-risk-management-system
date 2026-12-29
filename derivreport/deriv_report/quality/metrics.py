"""quality/metrics.py：LLM 输出的结构质量度量 + 基线比对。

不比对原文（LLM 非确定性），而比对**可验证的结构指标**：
- 章节覆盖、主张数量、类型分布、角色分布；
- 占位符使用与裸数字（幻觉）检出；
- 锚点可解析率、无锚点主张；
- 与基线相比的漂移（数量 ±30%、覆盖率、锚点率、长度）。

这些指标都能在离线跑，既能给 CI 当门槛，也能给人工评审做参考。
"""

from __future__ import annotations

import statistics
from collections import Counter

from ..contracts.logical import LogicalView
from ..contracts.result import CHAPTER_TITLES
from ..render.inline import PLACEHOLDER_RE
from ..report_spec import chapter_titles_for, normalize_edition
from ..rules.edit_guard import find_literal_numbers
from .anchors import anchor_stats

VALID_TYPES = {"FACT", "MODEL_RESULT", "MODEL_INTERPRETATION", "CASE_CONCLUSION", "DISCLAIMER"}


def claim_metrics(claims: list[dict], view: LogicalView | None = None,
                  edition: str = "detailed") -> dict:
    """核心质量指标。`view` 缺失时跳过锚点解析（仍统计总量）。"""
    total = len(claims)
    ids = [c.get("claim_id", "") for c in claims]
    sections = sorted({c.get("section_id", "") for c in claims})
    chapter_titles = chapter_titles_for(normalize_edition(edition))
    missing_sections = [sid for sid in chapter_titles if sid not in sections]

    by_type = Counter(c.get("claim_type", "") for c in claims)
    by_role = Counter(c.get("role", "body") for c in claims)
    by_criticality = Counter(c.get("criticality", "") for c in claims)

    literal_hits: list[str] = []
    placeholder_total = 0
    for claim in claims:
        text = claim.get("claim_text", "") or ""
        placeholder_total += len(PLACEHOLDER_RE.findall(text))
        hits = find_literal_numbers(text)
        if hits:
            literal_hits.append(f"{claim.get('claim_id')}:{hits}")

    lengths = [len(c.get("claim_text", "") or "") for c in claims]
    duplicates = [cid for cid, n in Counter(ids).items() if n > 1]
    invalid_types = sorted({t for t in by_type if t not in VALID_TYPES})

    metrics = {
        "count": total,
        "sections_covered": sections,
        "sections_missing": missing_sections,
        "by_type": dict(by_type),
        "by_role": dict(by_role),
        "by_criticality": dict(by_criticality),
        "placeholder_total": placeholder_total,
        "literal_number_claims": literal_hits[:20],
        "literal_number_count": len(literal_hits),
        "length_avg": round(statistics.mean(lengths), 1) if lengths else 0.0,
        "length_min": min(lengths) if lengths else 0,
        "length_max": max(lengths) if lengths else 0,
        "duplicate_claim_ids": duplicates,
        "invalid_claim_types": invalid_types,
        "disclaimer_count": by_type.get("DISCLAIMER", 0),
    }

    if view is not None:
        stats = anchor_stats(claims, view)
        metrics["anchors"] = stats
        metrics["anchor_rate"] = stats["rate"]
        metrics["claims_without_anchor"] = len(stats["claims_without_anchor"])
    else:
        metrics["anchor_total"] = sum(len(c.get("anchor_refs") or []) for c in claims)

    return metrics


def compare_metrics(
    baseline: dict,
    current: dict,
    *,
    count_tolerance: float = 0.30,
    anchor_rate_drop: float = 0.02,
    length_tolerance: float = 0.40,
) -> list[str]:
    """返回漂移问题清单（空 = 通过容忍度检查）。"""
    problems: list[str] = []

    base_count = baseline.get("count", 0) or 1
    delta = abs(current.get("count", 0) - base_count) / base_count
    if delta > count_tolerance:
        problems.append(
            f"主张数量漂移 {delta:.0%}（基线 {base_count} → 当前 {current.get('count')}，阈值 {count_tolerance:.0%}）"
        )

    regressed = sorted(set(baseline.get("sections_covered", [])) - set(current.get("sections_covered", [])))
    if regressed:
        problems.append(f"章节覆盖回退：{regressed}")

    base_rate = baseline.get("anchor_rate", 0.0)
    if current.get("anchor_rate", 0.0) < base_rate - anchor_rate_drop:
        problems.append(
            f"锚点可解析率下降：{base_rate:.2%} → {current.get('anchor_rate', 0.0):.2%}"
        )

    if current.get("literal_number_count", 0) > 0:
        problems.append(f"出现裸数字（数值幻觉）：{current['literal_number_count']} 条")

    if current.get("duplicate_claim_ids"):
        problems.append(f"claim_id 重复：{current['duplicate_claim_ids'][:5]}")

    if current.get("invalid_claim_types"):
        problems.append(f"非法 claim_type：{current['invalid_claim_types']}")

    if current.get("claims_without_anchor", 0) > 0:
        problems.append(f"存在无锚点主张：{current['claims_without_anchor']} 条")

    base_len = baseline.get("length_avg", 0) or 1
    delta_len = abs(current.get("length_avg", 0) - base_len) / base_len
    if delta_len > length_tolerance:
        problems.append(
            f"主张平均长度漂移 {delta_len:.0%}（{base_len} → {current.get('length_avg')}）"
        )

    return problems


def format_report(metrics: dict) -> str:
    """人读摘要（脚本与失败信息复用）。"""
    lines = [
        f"主张数：{metrics['count']}",
        f"章节覆盖：{len(metrics['sections_covered'])}/{len(chapter_titles)}"
        + (f"（缺 {metrics['sections_missing']}）" if metrics["sections_missing"] else ""),
        f"类型分布：{metrics['by_type']}",
        f"占位符总数：{metrics['placeholder_total']}",
        f"裸数字主张：{metrics['literal_number_count']}",
        f"平均长度：{metrics['length_avg']} 字",
    ]
    if "anchor_rate" in metrics:
        lines.append(
            f"锚点可解析率：{metrics['anchor_rate']:.2%}（{metrics['anchors']['valid']}/{metrics['anchors']['total']}）"
        )
        lines.append(f"无锚点主张：{metrics['claims_without_anchor']}")
    return "\n".join(lines)
