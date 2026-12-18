"""/metrics 与 llm_usage_flag（v8-D）。"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from api.main import app
from deriv_report.graph.nodes.n6_finalize import n6_finalize
from deriv_report.store.llm_calls import record
from deriv_report.store.mongo import get_db

client = TestClient(app)


def test_metrics_exposes_prometheus_text():
    db = get_db()
    db["dr_tasks"].delete_many({"task_id": "T-METRICS"})
    db["dr_tasks"].insert_one({"task_id": "T-METRICS", "status": "FINAL"})
    record("T-METRICS", "n2", input_tokens=100, output_tokens=50)

    resp = client.get("/metrics")
    assert resp.status_code == 200
    text = resp.text
    assert 'derivreport_tasks_total{status="FINAL"}' in text
    assert 'derivreport_llm_tokens_total{direction="input"}' in text
    assert "derivreport_llm_cost_yuan" in text
    assert "derivreport_queue_length" in text


def test_llm_usage_flag_follows_state(view=None):
    """N6 的 AI 生成标识必须反映真实是否用了 LLM。"""
    from pathlib import Path

    from deriv_report.adapters.upstream_v3 import build_logical_view

    root = Path(__file__).resolve().parents[2]
    view = build_logical_view(
        json.loads((root / "tests/fixtures/real_based/case_bundle_v3.0.json").read_text(encoding="utf-8")),
        json.loads((root / "tests/fixtures/real_based/derivative_bundle_v3.0.json").read_text(encoding="utf-8")),
    )
    state = {
        "task_id": "T-FLAG",
        "report_type": "HEDGE_STRATEGY_EVAL",
        "logical_view": view.model_dump_json(),
        "claims": [
            {
                "claim_id": "CLAIM-0001",
                "section_id": "S01",
                "claim_text": "覆盖率 {{mr:CHK-002.coverage_ratio}}。",
                "claim_type": "MODEL_RESULT",
                "criticality": "BLOCKING",
                "anchor_refs": ["CHK-002.coverage_ratio"],
            }
        ],
        "sections": [],
        "llm_used": True,
    }
    result = json.loads(n6_finalize(state)["result"])
    assert result["llm_usage_flag"] is True

    state["llm_used"] = False
    result = json.loads(n6_finalize(state)["result"])
    assert result["llm_usage_flag"] is False
