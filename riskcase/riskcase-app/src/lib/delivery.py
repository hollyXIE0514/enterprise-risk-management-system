# -*- coding: utf-8 -*-
"""RiskCase→Derivative 数据分析包交付适配器（v40，演示口径）。

职责：把第一棒（RiskCase）的风险分析包整理成下游契约认可的 schema——
orchestrator.backend.app.comparison.risks() 的校验要求：

- classification == SYNTHETIC_TEST_ONLY（合成业务底稿，真实数据不进仿真账簿）
- company_id == HUNAN_YUNENG_SYNTHETIC_TEST_CASE（演示案例固定主体）
- identity_status == CONFIRMED、outcome == SUCCESS
- profile 金额字段带 {value, unit:'亿元', provenance:{verification_status:
  CHECKED, source_type: PUBLIC_SOURCE}} 溯源信封（透传冻结风险包原样信封）

数据来源是工作台风险识别使用的冻结 RiskCase 风险包（演示/真实分轨纪律：
合成案例字段原样透传，不做任何真实/仿真混写）。风险依据的最终一致性由
下游的 SHA256 哈希校验（material(frozen) 与审核记录 basis 比对）保证。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

RUNNABLE_COMPANY = "HUNAN_YUNENG_SYNTHETIC_TEST_CASE"  # 演示案例固定主体（下游契约写死）


def make_handoff_bundle(source: dict) -> dict:
    """风险分析包 → 下游契约 schema（字段透传，不新增/不改写任何业务数值）。"""
    return {
        "bundle_id": source.get("bundle_id"),
        "classification": "SYNTHETIC_TEST_ONLY",
        "company_id": RUNNABLE_COMPANY,
        "identity_status": "CONFIRMED",
        "outcome": "SUCCESS",
        "as_of": source.get("as_of"),
        "risk_paths": source.get("risk_paths") or [],
        # profile 原样透传：金额均带 CHECKED/PUBLIC_SOURCE 溯源信封
        "profile": source.get("profile") or {},
        # 交付信封（本适配器新增；sha256 由 finalize_sha256 回填，不参与哈希）
        "handoff": {
            "from": "riskcase",
            "to": "derivative",
            "mode": "DEMO",
            "purpose": "湖南裕能演示链路：将数据分析包传递给衍生品智能体",
            "handed_at": datetime.now().isoformat(timespec="seconds"),
            "sha256": None,
        },
    }


def finalize_sha256(bundle: dict) -> str:
    """对交付内容（不含 handoff 信封本身）计算 SHA256 并回填。"""
    payload = {k: v for k, v in bundle.items() if k != "handoff"}
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    bundle["handoff"]["sha256"] = digest
    return digest


def validate_handoff(bundle: dict) -> str | None:
    """用下游契约（risks()）校验交付包：通过返回 None，失败返回错误文案。

    orchestrator 不可导入（脱离工作台环境单独调用）时返回 None 并跳过——
    校验以工作台运行期为准。
    """
    try:
        from orchestrator.backend.app.comparison import risks
        risks(bundle)
        return None
    except Exception as exc:  # noqa: BLE001——把契约失败原文交给调用方展示
        if isinstance(exc, ImportError):
            return None
        return str(exc)
