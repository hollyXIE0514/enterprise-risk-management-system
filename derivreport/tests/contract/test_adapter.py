"""适配器冒烟测试：v3.0 → LogicalView + 版本协商拦截。"""

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import (
    ContractViolationError,
    build_logical_view,
)

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests" / "fixtures" / "real_based"


def _load(name: str) -> dict:
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def test_build_logical_view():
    case = _load("case_bundle_v3.0.json")
    deriv = _load("derivative_bundle_v3.0.json")
    view = build_logical_view(case, deriv)

    assert view.company_profile.company_name == "湖南裕能新能源电池材料股份有限公司"
    assert len(view.company_facts) >= 8
    assert len(view.risk_paths) == 1
    assert len(view.case_records) == 5
    assert len(view.scenarios) == 3
    # 方向映射：COST_UP → INPUT_COST
    assert view.risk_paths[0].exposure_direction.value == "INPUT_COST"
    # model_runs 拆分
    assert view.pricing_result.run_id == "CALC-001"
    assert view.coverage_check.run_id == "CHK-002"
    # 数值治理：source_type 原样保留
    assert view.company_facts[0].value.source_type.value == "PUBLIC_SOURCE"


def test_schema_version_contract_violation():
    case = _load("case_bundle_v3.0.json")
    deriv = _load("derivative_bundle_v3.0.json")
    case["meta"]["schema_version"] = "2.0"
    with pytest.raises(ContractViolationError):
        build_logical_view(case, deriv)
