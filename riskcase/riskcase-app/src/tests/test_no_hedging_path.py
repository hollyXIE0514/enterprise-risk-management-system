"""无套保企业支持测试（v14 E）：未开展 → 零建仓判定 / 路线需求 / 量化照常。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.lib.analyze import CompanyForm, judge_exposure, run_analysis  # noqa: E402
from src.lib.analysis_flow import build_requirements  # noqa: E402
from src.lib.data_store import load_all  # noqa: E402

DATA = Path(__file__).resolve().parents[2] / "data"


def base_form_started():
    return dict(company_id="999999.SZ", company_name="新入行电池材料企业（演示）",
                main_business="磷酸铁锂正极材料生产", direction="买入",
                lithium_dependence="主原料", lithium_cost_ratio=0.40,
                revenue_100m=25.0, cost_total_100m=22.0, procurement_mode="散单为主",
                notional_end_100m=0.0, notional_purchased_100m=0.0,
                futures_ratio=0.0, hedge_years_disclosed=0, hedge_years_required=3,
                debt_ratio=0.55, gross_margin=0.04, ocf_to_revenue=0.02,
                as_of="2025", hedging_started="未开展")


def test_not_started_zero_coverage_hits():
    """未开展 → 覆盖率按 0 计（事实性零）→ 低配红线触发。"""
    exp = judge_exposure(CompanyForm(**base_form_started()))
    assert exp["c1"] == 0.0 and exp["c2"] == 0.0
    assert exp["red_line_status"] in ("hit", "hit_low") or exp["red_line_status"] == "hit"
    assert exp["hedging_started"] == "未开展"
    assert "尚未开展套保" in (exp.get("hedging_note") or "")


def test_started_form_unaffected():
    """已开展（默认）→ 正常现算路径不变。"""
    f = base_form_started()
    f["hedging_started"] = "已开展"
    f["notional_end_100m"] = 1.0
    f["notional_purchased_100m"] = 2.0
    exp = judge_exposure(CompanyForm(**f))
    assert exp["c1"] == pytest.approx(1.0 / 22.0, abs=1e-6)
    assert exp.get("hedging_note") is None


def test_roadmap_requirements():
    """未开展 → 四步建设路线（制度→额度→工具→验证），每步标注针对路径。"""
    exp = judge_exposure(CompanyForm(**base_form_started()))
    reqs = build_requirements(exp, None)
    assert len(reqs) == 4
    assert any("第一步" in r["requirement"] for r in reqs)
    assert all("addresses_path" in r for r in reqs)


@pytest.mark.skipif(not (DATA / "market_history.json").exists(),
                    reason="market_history.json 不入 Git，本地缺失时跳过")
def test_full_run_not_started():
    """全链：未开展企业跑完整分析——量化照常、参照照出、需求为路线。"""
    from src.lib.analysis_flow import build_analysis_flow
    store = load_all(str(DATA))
    r = run_analysis(CompanyForm(**base_form_started()), store, llm=lambda m, **kw: "x")
    assert r["exposure"]["hedging_started"] == "未开展"
    flow = build_analysis_flow(r, store, DATA)
    q = flow["risk_quant"]
    assert q["available"] is True                      # 量化不依赖套保数据
    assert q["net_ratio"] == 1.0                       # 未套保 → 全额裸露
    # 敏感性照算（B1 0.40 × 成本 22 亿）
    row = next(x for x in q["sensitivity"] if x["label"] == "+10%")
    assert row["cost_impact_yi"] == pytest.approx(0.88, abs=0.01)
    assert any("第一步" in x["requirement"] for x in flow["risk_management_requirement"])
    assert r["data_statement"]["kind"] == "DataStatement"
