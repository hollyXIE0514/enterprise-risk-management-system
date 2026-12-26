"""N3 正反辩论：遴选、兜底裁决、锚点校验、移除与透明披露。"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.graph.nodes.n3_debate import n3_debate, select_candidates
from deriv_report.graph.nodes.n6_finalize import n6_finalize

# 注意：包 __init__ 导出了同名函数，必须用 importlib 取模块本体才能 monkeypatch
n3_module = importlib.import_module("deriv_report.graph.nodes.n3_debate")

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"


@pytest.fixture(scope="module")
def view():
    return build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )


@pytest.fixture
def claims(view):
    run_id = view.pricing_result.run_id
    case_id = view.case_records[0].case_id if view.case_records else "CASE-A01"
    strong = [f"{run_id}.price", f"{run_id}.strike"]

    return [
        {
            "claim_id": "CLAIM-S06-A",
            "section_id": "S06",
            "claim_text": "该结构与该敞口匹配。",
            "claim_type": "MODEL_INTERPRETATION",
            "criticality": "BLOCKING",
            "anchor_refs": strong,
        },
        {
            "claim_id": "CLAIM-S11-B",
            "section_id": "S11",
            "claim_text": "续作成本可控。",
            "claim_type": "MODEL_INTERPRETATION",
            "criticality": "BLOCKING",
            "anchor_refs": [strong[0]],
        },
        {
            "claim_id": "CLAIM-S09-C",
            "section_id": "S09",
            "claim_text": "方案必然带来成本节约。",
            "claim_type": "MODEL_RESULT",
            "criticality": "BLOCKING",
            "anchor_refs": [],
        },
        {
            "claim_id": "CLAIM-S02-D",
            "section_id": "S02",
            "claim_text": "企业为锂电正极材料厂商。",
            "claim_type": "FACT",
            "criticality": "BLOCKING",
            "anchor_refs": [case_id],
        },
        {
            "claim_id": "CLAIM-DISCLAIMER",
            "section_id": "S12",
            "claim_text": "本报告结论仅为风险管理评估，不构成任何投资或交易建议。",
            "claim_type": "DISCLAIMER",
            "criticality": "BLOCKING",
            "anchor_refs": [],
        },
    ]


def _state(view, claims, report_type="HEDGE_STRATEGY_EVAL"):
    return {
        "task_id": "T-N3",
        "report_type": report_type,
        "logical_view": view.model_dump_json(),
        "claims": [dict(c) for c in claims],
        "sections": [],
        "online_mode": True,
        "model_writing": True,
    }


# ---------------------------------------------------------------------------
# 开关与遴选
# ---------------------------------------------------------------------------


def test_disabled_for_pricing_analysis(view, claims):
    state = _state(view, claims, report_type="PRICING_ANALYSIS")
    patch = n3_debate(state)
    assert patch["debate_summary"]["enabled"] is False
    assert "skipped" in patch["debate_summary"]["reason"]
    assert "claims" not in patch


def test_explicit_switch_enables_pricing(view, claims):
    state = {**_state(view, claims, report_type="PRICING_ANALYSIS"), "debate_enabled": True}
    patch = n3_debate(state)
    assert patch["debate_summary"]["enabled"] is True


def test_disclaimer_never_debated(view, claims):
    picked = select_candidates(claims, limit=10)
    assert all(c["claim_id"] != "CLAIM-DISCLAIMER" for c in picked)


def test_priority_sections_first(view, claims):
    picked = select_candidates(claims, limit=10)
    assert [c["claim_id"] for c in picked[:2]] == ["CLAIM-S06-A", "CLAIM-S11-B"]


def test_limit_applies(view, claims):
    assert len(select_candidates(claims, limit=1)) == 1


# ---------------------------------------------------------------------------
# 兜底裁决（无 API key）
# ---------------------------------------------------------------------------


def test_fallback_verdicts(view, claims):
    patch = n3_debate(_state(view, claims))
    verdicts = {r["claim_id"]: r["verdict"] for r in patch["debate_records"]}

    assert verdicts["CLAIM-S06-A"] == "SUPPORT"
    assert verdicts["CLAIM-S11-B"] == "CHALLENGE"   # 单锚点 + 高风险章节
    assert verdicts["CLAIM-S09-C"] == "FAIL"        # 无锚点
    assert patch["debate_summary"]["engine"] == "fallback"


def test_failed_claim_removed_and_disclosed(view, claims):
    patch = n3_debate(_state(view, claims))
    kept_ids = {c["claim_id"] for c in patch["claims"]}
    assert "CLAIM-S09-C" not in kept_ids
    removed = {r["claim_id"]: r for r in patch["removed_claims"]}
    assert "CLAIM-S09-C" in removed
    assert removed["CLAIM-S09-C"]["reason"].startswith("辩论裁决 FAIL")


def test_challenge_flags_claim(view, claims):
    patch = n3_debate(_state(view, claims))
    target = next(c for c in patch["claims"] if c["claim_id"] == "CLAIM-S11-B")
    assert target["debate_verdict"] == "CHALLENGE"
    assert target["review_flag"] == "需注意"
    assert target["debate_note"]


def test_absolute_wording_triggers_challenge(view, claims):
    tricky = [
        {
            "claim_id": "CLAIM-ABS",
            "section_id": "S09",
            "claim_text": "该方案必然完全消除价格风险。",
            "claim_type": "MODEL_INTERPRETATION",
            "criticality": "BLOCKING",
            "anchor_refs": [f"{view.pricing_result.run_id}.price"],
        }
    ]
    patch = n3_debate(_state(view, tricky))
    assert patch["debate_records"][0]["verdict"] == "CHALLENGE"


def test_summary_counts(view, claims):
    summary = n3_debate(_state(view, claims))["debate_summary"]
    assert summary["candidates"] == summary["debated"]
    assert summary["support"] + summary["challenge"] + summary["fail"] == summary["debated"]
    assert summary["removed"] == summary["fail"]


# ---------------------------------------------------------------------------
# LLM 结果也必须被代码重算（防模型自说自话）
# ---------------------------------------------------------------------------


def test_llm_verdict_is_reaggregated(view, claims, monkeypatch):
    def fake_llm(candidates, catalog=None, max_retries=2, **kwargs):
        return [
            {
                "claim_id": "CLAIM-S06-A",
                "turns": [
                    {"round": 1, "side": "pro", "point": "p", "anchors": [], "verdict": "SUPPORT", "reason": ""},
                    {"round": 1, "side": "con", "point": "c", "anchors": [], "verdict": "FAIL", "reason": "反方击穿"},
                ],
                "verdict": "SUPPORT",  # 模型自报错误结论
                "reason": "",
                "engine": "llm",
            }
        ]

    monkeypatch.setattr(n3_module, "debate_with_llm", fake_llm)
    patch = n3_debate(_state(view, claims))
    record = next(r for r in patch["debate_records"] if r["claim_id"] == "CLAIM-S06-A")
    assert record["verdict"] == "FAIL", "最终裁决必须由代码汇总，而不是采信模型自报"


def test_invalid_anchor_downgrades_turn(view, claims, monkeypatch):
    def fake_llm(candidates, catalog=None, max_retries=2, **kwargs):
        return [
            {
                "claim_id": "CLAIM-S06-A",
                "turns": [
                    {
                        "round": 1,
                        "side": "pro",
                        "point": "p",
                        "anchors": ["{{mr:NOPE-999.price}}"],
                        "verdict": "SUPPORT",
                        "impact": "MINOR",
                        "reason": "",
                    }
                ],
                "verdict": "SUPPORT",
                "reason": "",
                "engine": "llm",
            }
        ]

    monkeypatch.setattr(n3_module, "debate_with_llm", fake_llm)
    patch = n3_debate(_state(view, claims))
    record = next(r for r in patch["debate_records"] if r["claim_id"] == "CLAIM-S06-A")
    assert record["verdict"] == "CHALLENGE"
    assert record["turns"][0]["impact"] == "MATERIAL"
    assert "锚点不可解析" in record["turns"][0]["reason"]


def test_minor_challenge_does_not_block_claim(view, claims, monkeypatch):
    """只有 MINOR 质疑（"未量化"类补充意见）时，主张应判 SUPPORT。"""

    def fake_llm(candidates, catalog=None, max_retries=2, **kwargs):
        return [
            {
                "claim_id": "CLAIM-S06-A",
                "turns": [
                    {
                        "round": 1,
                        "side": "pro",
                        "point": "p",
                        "anchors": ["{{mr:CALC-001.price}}"],
                        "verdict": "SUPPORT",
                        "impact": "MINOR",
                        "reason": "",
                    },
                    {
                        "round": 1,
                        "side": "con",
                        "point": "c",
                        "anchors": ["{{mr:CALC-001.price}}"],
                        "verdict": "CHALLENGE",
                        "impact": "MINOR",
                        "reason": "缺少阈值化表述，属补充建议",
                    },
                ],
                "verdict": "CHALLENGE",
                "reason": "",
                "engine": "llm",
            }
        ]

    monkeypatch.setattr(n3_module, "debate_with_llm", fake_llm)
    patch = n3_debate(_state(view, claims))
    record = next(r for r in patch["debate_records"] if r["claim_id"] == "CLAIM-S06-A")
    assert record["verdict"] == "SUPPORT"


def test_ungrounded_turn_is_ignored(view, claims, monkeypatch):
    """没引锚点的发言不具证据分量：impact 降为 MINOR，不改变结论。"""

    def fake_llm(candidates, catalog=None, max_retries=2, **kwargs):
        return [
            {
                "claim_id": "CLAIM-S06-A",
                "turns": [
                    {
                        "round": 1,
                        "side": "con",
                        "point": "c",
                        "anchors": [],
                        "verdict": "CHALLENGE",
                        "impact": "MATERIAL",
                        "reason": "空口质疑",
                    }
                ],
                "verdict": "CHALLENGE",
                "reason": "",
                "engine": "llm",
            }
        ]

    monkeypatch.setattr(n3_module, "debate_with_llm", fake_llm)
    patch = n3_debate(_state(view, claims))
    record = next(r for r in patch["debate_records"] if r["claim_id"] == "CLAIM-S06-A")
    assert record["verdict"] == "SUPPORT"
    assert record["turns"][0]["impact"] == "MINOR"


# ---------------------------------------------------------------------------
# 与 N6 的衔接：移除项进入结果（透明披露）
# ---------------------------------------------------------------------------


def test_n6_carries_removed_claims(view, claims):
    state = _state(view, claims)
    state.update(n3_debate(state))
    state.update({"task_id": "T-N3", "sections": []})
    patch = n6_finalize(state)
    result = json.loads(patch["result"])
    removed_ids = {r["claim_id"] for r in result["removed_claims"]}
    assert "CLAIM-S09-C" in removed_ids


def test_debate_writes_trace(view, claims):
    """辩论过程落 dr_traces（不进报告、不进核查快照主体）。"""
    from deriv_report.store.mongo import get_db

    get_db()["dr_traces"].delete_many({"task_id": "T-N3-TRACE", "node": "n3_debate"})
    state = _state(view, claims)
    state["task_id"] = "T-N3-TRACE"
    n3_debate(state)

    traces = list(get_db()["dr_traces"].find({"task_id": "T-N3-TRACE", "node": "n3_debate"}))
    assert len(traces) == 1
    assert traces[0]["payload"]["summary"]["debated"] > 0
