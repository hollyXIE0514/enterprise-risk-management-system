"""Versioned synthetic RiskCase path; never an enterprise evidence bundle."""

from .run_core import RunSnapshot


SCENARIO_SOURCE_ID = "demo-scenario-v1"


def build_demo_case(run: RunSnapshot, checkpoint: dict) -> dict:
    if run.run_mode != "demo":
        raise ValueError("DEMO_MODE_REQUIRED")
    if (not checkpoint or checkpoint.get("task_id") != run.task_id or
            checkpoint.get("generation_id") != run.generation_id or
            checkpoint.get("input_hash") != run.input_hash or checkpoint.get("demo_only") is not True):
        raise ValueError("DEMO_CHECKPOINT_MISMATCH")
    quantity = checkpoint.get("quantity")
    if (not isinstance(quantity, dict) or quantity.get("source_type") != "DEMO_ASSUMPTION" or
            quantity.get("field_status") != "UNKNOWN" or
            quantity.get("reference_id") != "mvp-fixture-v1" or
            quantity.get("value") != 2000 or quantity.get("unit") != "吨/月"):
        raise ValueError("INVALID_DEMO_QUANTITY")
    path = [
        ("商品业务关联", "DEMO_ASSUMPTION", "假设演示主体在未来期间需要采购合成商品。",
         [], ["真实业务关联"]),
        ("敞口方向", "CONDITIONAL_INFERENCE", "若持续采购且没有完全对冲，价格上行可能增加采购成本。",
         ["未来确有采购需求"], ["净敞口", "既有对冲"]),
        ("价格传导", "CONDITIONAL_INFERENCE", "若合同价格随市场变化且不能完全转嫁，成本可能承压。",
         ["合同价格随市场变化"], ["合同定价", "库存覆盖", "转嫁能力"]),
        ("经营影响", "CONDITIONAL_INFERENCE", "若成本增加且未被其他因素抵消，现金流可能承压。",
         ["成本增加未被抵消"], ["实际幅度", "实际期间", "其他抵消因素"]),
    ]
    risk_path = [{"step": index, "title": title, "support_type": support,
                  "statement": statement, "premises": premises, "unknowns": unknowns,
                  "reference_ids": [SCENARIO_SOURCE_ID]}
                 for index, (title, support, statement, premises, unknowns) in enumerate(path, 1)]
    synthetic_sources = [
        {"source_id": quantity["reference_id"], "source_type": "DEMO_ASSUMPTION",
         "scope": "固定演示数量", "quantity": {"value": quantity["value"], "unit": quantity["unit"]}},
        {"source_id": SCENARIO_SOURCE_ID, "source_type": "DEMO_ASSUMPTION",
         "scope": "代码内固定的四环节情景模板", "statements": [item["statement"] for item in risk_path]},
    ]
    return {"schema_version": "demo-case.v1", "task_id": run.task_id,
            "generation_id": run.generation_id, "input_version": run.input_version,
            "input_hash": run.input_hash, "source_type": "DEMO_ASSUMPTION",
            "scenario_quantity": {key: quantity[key] for key in
                                  ("value", "unit", "source_type", "field_status", "reference_id")},
            "risk_path": risk_path, "synthetic_sources": synthetic_sources,
            "verified_fact_cards": []}
