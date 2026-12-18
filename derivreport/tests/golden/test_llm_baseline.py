"""真实 LLM 回归基线：冻结的 118 条主张 + 结构质量门槛 + 全链路烟测。

基线由 `scripts/llm_baseline.py --update` 生成；本文件在**离线**环境验证它，
防止"改了 prompt / 数据 / 规则后质量悄悄退化"。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.graph.nodes import n3_debate, n4_render, n5_verify, n6_finalize
from deriv_report.quality.metrics import claim_metrics, compare_metrics
from deriv_report.render.typst import build_data
from deriv_report.rules.edit_guard import check_document

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "data/golden/llm_baseline"
CLAIMS_PATH = BASE / "claims_v1.json"
META_PATH = BASE / "meta.json"
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"


@pytest.fixture(scope="module")
def view():
    return build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )


@pytest.fixture(scope="module")
def baseline_claims():
    if not CLAIMS_PATH.exists():
        pytest.skip("尚未生成 LLM 基线（运行 scripts/llm_baseline.py --update）")
    return json.loads(CLAIMS_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def baseline_meta():
    if not META_PATH.exists():
        pytest.skip("缺少基线元数据")
    return json.loads(META_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def metrics(baseline_claims, view):
    return claim_metrics(baseline_claims, view)


# ---------------------------------------------------------------------------
# 基线自身必须干净
# ---------------------------------------------------------------------------


def test_meta_records_reproducibility_fields(baseline_meta):
    for key in ("model", "prompt_version", "created_at", "bundles", "metrics"):
        assert key in baseline_meta
    assert baseline_meta["bundles"]["case_sha256"]
    assert baseline_meta["bundles"]["derivative_sha256"]
    assert baseline_meta["prompt_version"].startswith("n2-")


def test_baseline_is_substantial(metrics):
    assert metrics["count"] >= 80, f"主张太少：{metrics['count']}"
    assert len(metrics["sections_covered"]) == 12, metrics["sections_missing"]


def test_baseline_has_no_literal_numbers(metrics):
    """LLM 零数值接触：基线里不允许出现具体数值。"""
    assert metrics["literal_number_count"] == 0, metrics["literal_number_claims"]


def test_baseline_anchors_all_resolvable(metrics):
    assert metrics["anchor_rate"] >= 0.98, metrics["anchors"]["invalid"]
    assert metrics["claims_without_anchor"] == 0


def test_baseline_structure_clean(metrics):
    assert metrics["duplicate_claim_ids"] == []
    assert metrics["invalid_claim_types"] == []
    assert metrics["disclaimer_count"] >= 1
    assert metrics["placeholder_total"] > 200


# ---------------------------------------------------------------------------
# 用冻结基线跑全链路（离线，无 LLM）
# ---------------------------------------------------------------------------


def _state(view, claims):
    return {
        "task_id": "T-LLM-BASELINE",
        "report_type": "HEDGE_STRATEGY_EVAL",
        "logical_view": view.model_dump_json(),
        "claims": [dict(c) for c in claims],
        "sections": [],
    }


def test_frozen_baseline_runs_through_pipeline(view, baseline_claims):
    state = _state(view, baseline_claims)
    state.update(n3_debate(state))
    state.update(n4_render(state))
    state.update(n5_verify(state))
    state.update(n6_finalize(state))

    result = json.loads(state["result"])
    assert len(result["chapters"]) == 12
    assert result["removed_claims"] is not None
    assert state.get("doc_model", {}).get("blocks")


def test_frozen_baseline_passes_numeric_guard(view, baseline_claims):
    """构造文档模型后跑 E01/E02：基线必须零数值幻觉、零不可解析引用。"""
    state = _state(view, baseline_claims)
    state.update(n3_debate(state))
    state.update(n4_render(state))

    from deriv_report.contracts.doc_model import DocModel

    doc = DocModel.model_validate(state["doc_model"])
    data = build_data(view, report_date="2026-09-30", task_id="T-LLM-BASELINE")
    report = check_document(doc, state["claims"], data)

    blocking_e01 = [f for f in report.by_rule("E01") if f.level == "BLOCKING"]
    blocking_e02 = [f for f in report.by_rule("E02") if f.level == "BLOCKING"]
    assert blocking_e01 == [], [f.message for f in blocking_e01][:3]
    assert blocking_e02 == [], [f.message for f in blocking_e02][:3]


def test_debate_produces_records_on_baseline(view, baseline_claims):
    patch = n3_debate(_state(view, baseline_claims))
    summary = patch["debate_summary"]
    assert summary["enabled"] is True
    assert summary["candidates"] > 0
    assert summary["debated"] == summary["candidates"]
    assert patch["debate_records"]


# ---------------------------------------------------------------------------
# 实时比对（默认跳过）：LLM_LIVE_TEST=1 且配置了密钥时运行
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    os.environ.get("LLM_LIVE_TEST") != "1",
    reason="实时 LLM 比对默认关闭（设 LLM_LIVE_TEST=1 开启，会产生 API 调用与费用）",
)
def test_live_generation_matches_baseline(baseline_meta, view):
    from deriv_report.claims.builder import PROMPT_VERSION
    from deriv_report.config import settings
    from deriv_report.graph.nodes import n0_receive_validate, n1_plan_structure, n2_build_claims

    if not settings.DEEPSEEK_API_KEY:
        pytest.skip("未配置 DEEPSEEK_API_KEY")

    state = {
        "task_id": "T-LLM-LIVE",
        "report_type": "HEDGE_STRATEGY_EVAL",
        "input_refs": {
            "case_bundle_path": str(CASE),
            "derivative_bundle_path": str(DERIV),
        },
    }
    for node in (n0_receive_validate, n1_plan_structure, n2_build_claims):
        state.update(node(state) or {})

    claims = state.get("claims") or []
    assert len(claims) > 6, "疑似回退到确定性桩"

    current = claim_metrics(claims, view)
    problems = compare_metrics(baseline_meta["metrics"], current)
    assert not problems, "；".join(problems)
    assert PROMPT_VERSION == baseline_meta["prompt_version"]
