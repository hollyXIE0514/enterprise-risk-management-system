"""LLM 计量：token 汇总、成本估算、预算闸（v8-D）。"""

from __future__ import annotations

from deriv_report.store.llm_calls import (
    estimate_cost,
    over_budget,
    record,
    summarize,
    total_tokens,
)
from deriv_report.store.mongo import get_db

TASK = "T-LLM-CALLS"


def _clean():
    get_db()["dr_llm_calls"].delete_many({"task_id": TASK})


def test_record_and_summarize():
    _clean()
    record(TASK, "n2", chapter="S01", input_tokens=1000, output_tokens=500, latency_ms=800)
    record(TASK, "n3", input_tokens=200, output_tokens=100)
    record(TASK, "n2", chapter="S02", cached=True)

    summary = summarize(TASK)
    assert summary["calls"] == 3
    assert summary["cached_calls"] == 1
    assert summary["input_tokens"] == 1200
    assert summary["output_tokens"] == 600
    assert summary["total_tokens"] == 1800
    assert summary["by_node"]["n2"] == 1500
    assert summary["by_node"]["n3"] == 300


def test_cost_estimate_uses_prices():
    cost = estimate_cost(1_000_000, 1_000_000)
    assert cost > 0
    assert estimate_cost(0, 0) == 0


def test_budget_gate(monkeypatch):
    _clean()
    monkeypatch.setattr("deriv_report.store.llm_calls.settings.MAX_TOKENS_PER_TASK", 1000)
    assert not over_budget(TASK)
    record(TASK, "n2", input_tokens=800, output_tokens=300)
    assert total_tokens(TASK) == 1100
    assert over_budget(TASK) is True


def test_budget_disabled_means_never_over(monkeypatch):
    _clean()
    monkeypatch.setattr("deriv_report.store.llm_calls.settings.MAX_TOKENS_PER_TASK", 0)
    record(TASK, "n2", input_tokens=10_000_000, output_tokens=0)
    assert over_budget(TASK) is False
