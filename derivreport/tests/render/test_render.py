"""渲染层测试：单位三铁律 + 六命名空间占位符解析。"""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.contracts.logical import SourceType, ValueWithMeta
from deriv_report.render.formatter import format_numeric
from deriv_report.render.placeholders import PlaceholderError, PlaceholderResolver, normalize_placeholders

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests" / "fixtures" / "real_based"


def _vm(value, unit, display_unit, precision, source_type="CALCULATION"):
    return ValueWithMeta(
        value=Decimal(value),
        unit=unit,
        display_unit=display_unit,
        display_precision=precision,
        source_type=SourceType(source_type),
        source_ref="X",
    )


def _view():
    case = json.loads((GOLDEN / "case_bundle_v3.0.json").read_text(encoding="utf-8"))
    deriv = json.loads((GOLDEN / "derivative_bundle_v3.0.json").read_text(encoding="utf-8"))
    return build_logical_view(case, deriv)


# ---- formatter ----

def test_ratio_to_percent():
    assert format_numeric(_vm("0.48", "ratio", "%", 2)) == "48.00%"


def test_percent_raw():
    assert format_numeric(_vm("117.60", "%", "%", 2)) == "117.60%"


def test_yuan_to_wan():
    assert format_numeric(_vm("34624768328.39", "元", "万元", 2)) == "3,462,476.83 万元"


def test_gamma_precision_6():
    assert format_numeric(_vm("0.000022", "1/(元/吨)", "1/(元/吨)", 6)) == "0.000022 (元/吨)^-1"


def test_vega_unit_normalized():
    assert format_numeric(_vm("132.5934", "元/吨 per 1%", "元/吨 per 1%", 4)) == "132.5934 元/吨/%"


def test_negative_half_up():
    assert format_numeric(_vm("-83.30", "%", "%", 2)) == "-83.30%"


# ---- placeholders ----

def test_placeholder_mr():
    r = PlaceholderResolver(_view())
    assert r.resolve("{{mr:CALC-001.price}}") == "2,280.19 元/吨"


def test_placeholder_fact():
    r = PlaceholderResolver(_view())
    assert r.resolve("{{fact:FACT-FIN-001}}") == "3,462,476.83 万元"


def test_placeholder_case():
    r = PlaceholderResolver(_view())
    assert r.resolve("{{case:CASE-A01.shock_magnitude}}") == "117.60%"


def test_placeholder_static():
    r = PlaceholderResolver(_view(), constants={"REPORT_DATE": "2026-09-30"})
    assert r.resolve("{{static:REPORT_DATE}}") == "2026-09-30"


def test_placeholder_ctx_whitelist():
    r = PlaceholderResolver(_view())
    assert r.resolve("{{ctx:EV-001.title}}") == "湖南裕能《2025 年年度报告》"


def test_placeholder_ctx_numeric_rejected():
    r = PlaceholderResolver(_view())
    with pytest.raises(PlaceholderError):
        r.resolve("{{ctx:EV-001.value}}")  # ctx 禁数值


def test_placeholder_miss_raises():
    r = PlaceholderResolver(_view())
    with pytest.raises(PlaceholderError):
        r.resolve("{{mr:NOPE-999.price}}")


def test_normalize_loose_placeholder():
    """LLM 松散占位符规范化：单花括号/点分隔 → 标准格式。"""
    assert normalize_placeholders("{mr.CALC-001.price}") == "{{mr:CALC-001.price}}"
    assert normalize_placeholders("{{mr.CALC-001.price}}") == "{{mr:CALC-001.price}}"
    r = PlaceholderResolver(_view())
    assert r.resolve("价格 {mr.CALC-001.price} 元") == "价格 2,280.19 元/吨 元"


# ---- charts ----

def test_charts_generate_svg():
    from deriv_report.render.charts import (
        case_shock_comparison,
        clause_match_matrix,
        company_profile_chart,
        demand_layer_chart,
        exposure_sensitivity,
        payoff_diagram,
        price_history,
        risk_path_diagram,
        scenario_comparison,
    )

    v = _view()
    for fn in (
        company_profile_chart,
        risk_path_diagram,
        demand_layer_chart,
        case_shock_comparison,
        clause_match_matrix,
        payoff_diagram,
        price_history,
        scenario_comparison,
        exposure_sensitivity,
    ):
        uri = fn(v)
        assert uri.startswith("data:image/svg+xml;base64,")
