"""评测工具：辩论 precision/recall 与 prompt 迭代对比（v8-F）。"""

from __future__ import annotations

from deriv_report.quality.debate_eval import evaluate
from deriv_report.quality.prompt_eval import diff_runs, format_diff, summarize_run


def test_debate_perfect_match():
    labels = {"A": "FAIL", "B": "CHALLENGE", "C": "SUPPORT"}
    records = [
        {"claim_id": "A", "verdict": "FAIL"},
        {"claim_id": "B", "verdict": "CHALLENGE"},
        {"claim_id": "C", "verdict": "SUPPORT"},
    ]
    result = evaluate(labels, records)
    assert result["fail"]["precision"] == 1.0
    assert result["fail"]["recall"] == 1.0
    assert result["challenge"]["f1"] == 1.0
    assert result["evaluated"] == 3


def test_debate_mismatch_and_partial_coverage():
    labels = {"A": "FAIL", "B": "FAIL", "C": "CHALLENGE"}
    records = [
        {"claim_id": "A", "verdict": "FAIL"},
        {"claim_id": "B", "verdict": "CHALLENGE"},
        # C 未被辩论覆盖
    ]
    result = evaluate(labels, records)
    assert result["fail"]["tp"] == 1
    assert result["fail"]["recall"] == 0.5
    assert result["evaluated"] == 2
    assert result["coverage"] == round(2 / 3, 4)


def test_debate_empty_labels():
    result = evaluate({}, [{"claim_id": "A", "verdict": "FAIL"}])
    assert result["evaluated"] == 0
    assert result["fail"]["precision"] == 0.0


def test_prompt_eval_summarize_and_diff():
    metrics = {
        "count": 100,
        "sections_covered": [f"S{i:02d}" for i in range(1, 13)],
        "anchor_rate": 0.98,
        "literal_number_count": 0,
        "length_avg": 250.0,
    }
    base = summarize_run(metrics, prose_avg=90.0, cost={"total_tokens": 50000, "estimated_cost": 0.15})
    current = summarize_run(
        {**metrics, "count": 110, "anchor_rate": 1.0},
        prose_avg=94.0,
        semantic={"unsupported_ratio": 0.1},
        cost={"total_tokens": 45000, "estimated_cost": 0.12},
    )
    diffs = {d["key"]: d for d in diff_runs(base, current)}
    assert diffs["claims"]["better"] is True
    assert diffs["anchor_rate"]["better"] is True
    assert diffs["prose_avg"]["better"] is True
    assert diffs["total_tokens"]["better"] is True
    assert diffs["literal_numbers"]["better"] is None
    assert "↑" in format_diff(list(diffs.values()))
