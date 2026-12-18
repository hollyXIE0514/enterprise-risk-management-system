"""Deterministic, text-only qualitative preview from an explicit demo fixture."""

from .run_core import RunSnapshot
from .demo_case import SCENARIO_SOURCE_ID, build_demo_case


LABEL = "模拟情景，非企业事实"
_TITLES = (
    "执行摘要", "企业画像", "风险路径", "需求", "可比案例", "风险与产品匹配",
    "产品结构", "建模校准", "定价与效果", "风险敏感度", "对冲与控制", "假设局限与免责",
)
_GAPS = ["真实商品业务关联", "合同定价", "库存与转嫁", "净敞口", "已存在对冲",
         "获准行情", "适用条款", "业务复核"]


def build_demo_preview(run: RunSnapshot, checkpoint: dict) -> dict:
    case = build_demo_case(run, checkpoint)
    quantity = case["scenario_quantity"]
    reference_id = quantity["reference_id"]
    risk_path = case["risk_path"]
    claims = [{"claim_id": f"DEMO-PATH-{item['step']}", "statement": item["statement"],
               "support_type": item["support_type"], "reference_ids": item["reference_ids"]}
              for item in risk_path]
    claims.append({"claim_id": "DEMO-QUANTITY",
                   "statement": f"演示数量 {quantity['value']} {quantity['unit']}",
                   "support_type": "DEMO_ASSUMPTION", "reference_ids": [reference_id]})
    synthetic_sources = case["synthetic_sources"]
    paragraphs = (
        "这是固定合成输入的定性流程预览。四环节均为情景假设或条件推断，不能说明演示名称所指企业的实际风险；关键缺口见末章。",
        "任务名称仅用于检验主体输入与页面流程。本预览没有真实企业画像或业务事实。",
        f"情景数量为 {quantity['value']} {quantity['unit']}（DEMO_ASSUMPTION；引用 {reference_id}）。四环节仅表示假设采购、可能的敞口方向、条件性传导和可能的经营影响。",
        "情景目标是假设采购成本波动需要管理；真实需求须核对采购计划、合同、库存和既有对冲。",
        "没有具备原始事件、适用期间与再使用条件的可比案例，本章不构造案例。",
        "真实风险方向、敞口和适用条件尚未核实，本预览不推荐企业适用产品。",
        "产品条款尚未由用户共同确定；没有可用于企业决策的结构或合约说明。",
        "缺少获准行情、真实敞口、适用条款和模型验证，因此不进行校准。",
        "没有研究估值、市场报价、套保效果或回测结果；演示数量不构成企业敞口。",
        "若采购价格上涨、库存及销售传导不同，影响方向可能变化；敏感因子与幅度未知。",
        "任何真实对冲方案都需核对风险方向、数量、期限及风险限制。本预览不给交易指令。",
        "本预览仅用于软件流程验收。演示数量与四环节不是企业事实；真实来源许可、业务复核、敞口、行情和条款均待确认。",
    )
    chapters = [{"number": index, "title": title, "label": LABEL,
                 "paragraphs": [paragraphs[index - 1]],
                 "claim_ids": [claim["claim_id"] for claim in claims] if index == 3 else []}
                for index, title in enumerate(_TITLES, 1)]
    valid = (len(chapters) == 12 and all(chapter["label"] == LABEL and chapter["paragraphs"]
                                         for chapter in chapters) and
             {claim["claim_id"] for claim in claims} ==
             {claim_id for chapter in chapters for claim_id in chapter["claim_ids"]} and
             all(claim["reference_ids"] == [SCENARIO_SOURCE_ID] and
                 claim["statement"] in synthetic_sources[1]["statements"]
                 for claim in claims if claim["claim_id"].startswith("DEMO-PATH-")) and
             claims[-1]["reference_ids"] == [reference_id] and
             claims[-1]["statement"] ==
             f"演示数量 {synthetic_sources[0]['quantity']['value']} {synthetic_sources[0]['quantity']['unit']}")
    if not valid:
        raise ValueError("DEMO_PREVIEW_VALIDATION_FAILED")
    return {"schema_version": "demo-report-preview.v1", "task_id": run.task_id,
            "generation_id": run.generation_id, "input_version": run.input_version,
            "input_hash": run.input_hash, "company_name": run.company_name,
            "report_type": "DEMO_QUALITATIVE_PREVIEW", "status": "PREVIEW_ONLY",
            "label": LABEL, "source_type": "DEMO_ASSUMPTION",
            "scenario_quantity": quantity,
            "risk_path": risk_path, "synthetic_sources": synthetic_sources,
            "verified_fact_cards": case["verified_fact_cards"], "model_runs": [],
            "claims": claims, "chapters": chapters, "data_gaps": _GAPS.copy(),
            "validation": {"status": "PASS", "checks": ["TWELVE_LABELED_CHAPTERS",
                                                   "CLAIMS_TRACE_TO_SYNTHETIC_SOURCES",
                                                   "NO_VERIFIED_FACT_OR_MODEL_RUN"]}}
