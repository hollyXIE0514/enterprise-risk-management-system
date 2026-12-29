"""build_risk_quant 确定性测算测试：敏感性 / 情景重放 / 净敞口折算 / 缺口纪律。

market_history.json 不入 Git（本地行情数据）——缺失时整模块跳过，
不在无行情环境误报。
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.lib.analysis_flow import build_risk_quant  # noqa: E402

DATA = Path(__file__).resolve().parents[2] / "data"

if not (DATA / "market_history.json").exists():
    pytestmark = pytest.mark.skip(reason="market_history.json 不入 Git，本地缺失时跳过")


def _exp(c1=0.006, b1=0.65):
    """表单目标同构 dict：B1=65%、收入 100 亿、成本 80 亿（碳酸锂成本 52 亿）。"""
    return {"company_id": "T", "c1": c1,
            "target": {"indicators": {"B1": b1, "B2": 100.0}, "cost_total_100m": 80.0}}


def test_sensitivity_values_and_net_folding():
    q = build_risk_quant(_exp(), DATA)
    assert q["available"] is True
    assert q["lithium_cost_yi"] == 52.0
    assert q["lc_vol_annual"] is not None and q["lc_vol_annual"] > 0
    row = next(r for r in q["sensitivity"] if r["label"] == "+10%")
    assert row["cost_impact_yi"] == 5.2
    # 毛利率 Δ 口径：涨价压缩毛利率 → 负
    assert row["gm_impact_pp"] == -5.2
    # 净列 = (1 - C1) × 折算：C1=0.6% → 0.994 × 5.2
    assert abs(row["net_gm_impact_pp"] - -5.2 * 0.994) < 0.01
    assert row["net_cost_impact_yi"] == 5.17
    # 跌价行：成本节约（绿）、毛利率改善（正）
    down = next(r for r in q["sensitivity"] if r["label"] == "-10%")
    assert down["cost_impact_yi"] == -5.2
    assert down["gm_impact_pp"] == 5.2


def test_scenario_replay_has_full_years():
    q = build_risk_quant(_exp(), DATA)
    years = {r["year"] for r in q["scenario_replay"]}
    assert {"2024", "2025"} <= years            # 两个完整年度
    assert any(a["year"] == "2023" and a["partial"] for a in q["annual_changes"])
    big = max(q["scenario_replay"], key=lambda r: abs(r["price_change"]))
    assert abs(big["price_change"]) > 0.2       # 三年碳酸锂波动远超 ±20%


def test_net_flips_when_overhedge():
    """C1>1 超配：净列反号（上行时净影响为负=期货盈利盖过成本上升）。"""
    q = build_risk_quant(_exp(c1=1.5), DATA)
    row = next(r for r in q["sensitivity"] if r["label"] == "+10%")
    assert row["cost_impact_yi"] > 0
    assert row["net_cost_impact_yi"] < 0
    assert q["net_ratio"] < 0
    assert any("投机敞口" in n for n in q["notes"])


def test_net_none_when_c1_unknown():
    """C1 未知 → 净列 None（不猜），毛表列照算。"""
    q = build_risk_quant(_exp(c1=None), DATA)
    row = next(r for r in q["sensitivity"] if r["label"] == "+10%")
    assert q["net_ratio"] is None
    assert row["net_gm_impact_pp"] is None
    assert row["gm_impact_pp"] == -5.2   # Δ 口径：涨价压缩毛利率


def test_missing_b1_honest_gap():
    q = build_risk_quant(_exp(b1=None), DATA)
    assert q["available"] is False
    assert "不插补" in q["note"]
    assert not q.get("sensitivity")      # honest 分支不含敏感性表
    # 行情侧可算项仍披露
    assert q["lc_vol_annual"] is not None
