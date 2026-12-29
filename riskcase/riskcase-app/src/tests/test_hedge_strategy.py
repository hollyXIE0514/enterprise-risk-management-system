"""套保策略画像层测试（v14 D，老师问题 4）：标签判定 / 结构要素 / 学习建议。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.lib.hedge_strategy import (  # noqa: E402
    build_learning_advice, infer_strategy,
)

DATA = Path(__file__).resolve().parents[2] / "data"


def _store(case_id, cg1=1.0, cg2=0.30, cg3_n=5, cg4=("期货", "期权"), cg5=0.8,
           deriv_c1=None, zero=False, margin=False):
    store = {"c_governance": {"companies": {case_id: {
        "cg1_system": {"level": cg1},
        "cg2_commitment": {"ratio": cg2},
        "cg3_continuity": {"n_years": cg3_n, "score": min(cg3_n / 3, 1.0)},
        "cg4_instruments": {"instruments": list(cg4)},
        "cg5_result": {"score": cg5},
    }}}, "deriv_notes": [], "companies": [],
           "financials": [{"company_id": case_id, "year": 2025, "cost_total_100m": 1.0}]}
    if deriv_c1 is not None or zero:
        store["deriv_notes"].append({"company_id": case_id, "year": 2025,
                                     "notional_end_100m": deriv_c1,
                                     "notional_purchased_100m": None,
                                     "zero_disclosed": zero, "source_type": "REAL"})
    company = {"company_id": case_id, "company_name": case_id,
               "effect_verification": {"classification":
                   "STABLE_EFFECTIVE" if cg5 >= 0.6 else "VOLATILE_UNVERIFIED"}}
    if margin:
        company["actual_margin_balance"] = {"series": [
            {"as_of": "2024-12-31", "margin_balance_yi": 4.2}]}
    return store, company


def test_institutional_steady():
    """制度化稳健型：制度+连续+效果稳——好同学。"""
    store, company = _store("A", cg1=1.0, cg3_n=5, cg5=0.8)
    p = infer_strategy("A", company, store)
    assert p["strategy_label"] == "制度化稳健型"
    assert p["good_or_bad"] == "好同学"
    assert "熨平" in p["why"] or "制度化执行" in p["why"]
    assert any("连续 5 年" in x for x in p["practices"])


def test_paper_commitment():
    """纸面承诺型：授权高+无持仓证据+结果差——坏同学。"""
    store, company = _store("B", cg2=0.45, cg5=0.0, cg3_n=4)
    p = infer_strategy("B", company, store)
    assert p["strategy_label"] == "纸面承诺型"
    assert p["good_or_bad"] == "坏同学"
    assert "授权与执行脱节" in p["why"]


def test_zero_position():
    """零建仓型：真实披露零持仓——最差。"""
    store, company = _store("C", deriv_c1=0, zero=True)
    p = infer_strategy("C", company, store)
    assert p["strategy_label"] == "零建仓型"
    assert "从未建仓" in p["why"] or "零持仓" in p["why"]


def test_over_hedge():
    """高配投机型：金标准覆盖率超超配线。"""
    store, company = _store("D", deriv_c1=2.0, cg5=0.7)
    p = infer_strategy("D", company, store)
    assert p["strategy_label"] == "高配投机型"
    assert "套保仓位放大亏损" in p["why"]


def test_low_under_exposed():
    """低配裸露型：覆盖率低于线 + 结果差。"""
    store, company = _store("E", deriv_c1=0.004, cg5=0.1)
    p = infer_strategy("E", company, store)
    assert p["strategy_label"] == "低配裸露型"


def test_insufficient_data():
    """待观察型：无治理数据不硬判。"""
    store = {"c_governance": {"companies": {}}, "deriv_notes": [], "companies": []}
    company = {"company_id": "F", "company_name": "F"}
    p = infer_strategy("F", company, store)
    assert p["strategy_label"] == "待观察型"


def test_learning_advice_says_structure():
    """学习建议必须说清"学习怎样的结构"——五维度分条 + 具体结构值与差距（负责人要求）。

    v33：一段式 wording 改为 dimensions 分条（制度与治理/衍生品结构/套保组合
    与规模/经营策略配套/您与它的差距）；效果不再给"满分 100"式得分——结果
    代理分是内部评分口径，报告侧改用结果侧定性描述（负责人 2026-12-29 反馈）。
    """
    store, _ = _store("300074", cg1=1.0, cg2=0.45, cg3_n=6,
                      cg4=("期货", "期权", "掉期"), cg5=0.85)
    company_g = {"company_id": "300074", "company_name": "标杆企业",
                 "effect_verification": {"classification": "STABLE_EFFECTIVE",
                                         "gm_volatility_pp": 0.9, "negative_gm_years": 0}}
    store["companies"].append(company_g)

    exp = {"company_id": "999", "company_name": "用户企业",
           "direction_code": "INPUT_COST", "hedging_started": "已开展",
           "c1": 0.05,
           "target": {"indicators": {"CG2": 0.10, "C4_years_disclosed": 1, "CG4": 0.5}},
           "scenario": {"business_scenario": "optimistic"}}
    # v34：相似度榜第一 ≠ 标杆企业（画像是坏同学）→ 必须给出标杆选择说明；
    # 榜首企业需在库内有策略画像（纸面承诺型坏同学）
    store_b, company_b = _store("BAD", cg2=0.45, cg5=0.0, cg3_n=4)
    store_b["companies"].append(company_b)
    store["c_governance"]["companies"].update(store_b["c_governance"]["companies"])
    store["companies"].append(company_b)
    result = {"referenceable": [{"company_id": "300074", "company_name": "标杆企业",
                                 "total_score": 0.9}],
              "not_referenceable": [],
              "matches": [{"company_name": "BAD", "total_score": 0.95,
                           "match_id": "M-999-REF-BAD-2025"}]}
    adv = build_learning_advice(exp, result, store)
    first = adv["advice"][0]
    assert first["role"] == "标杆结构（向它学什么）"
    # v34 标杆选择说明：榜首（坏同学画像）落选的理由要写清
    sn = first["selection_note"]
    assert sn and "相似度最高" in sn and "95%" in sn and "纸面承诺型" in sn
    assert "标杆企业" in sn and "90%" in sn
    dims = {d["title"]: d["points"] for d in first["dimensions"]}
    assert len(dims) == 5                              # 五维度齐备
    assert any("制度与治理" in t for t in dims)
    assert any("衍生品结构" in t for t in dims)
    assert any("套保组合与规模" in t for t in dims)
    assert any("经营策略配套" in t for t in dims)
    assert any("差距" in t for t in dims)
    all_points = [p for pts in dims.values() for p in pts]
    assert any("45%" in p for p in all_points)         # 授权强度具体值
    assert any("连续 6 年" in p for p in all_points)   # 连续披露年数
    assert any(p.startswith("期货：") for p in all_points)   # 工具角色落到品种
    assert any("行权价" in p for p in all_points)      # 期权给到参数级
    assert not any("满分" in p for p in all_points)    # 不再出现满分制得分
    assert "满分" not in first["wording"]
    gap_pts = dims[[t for t in dims if "差距" in t][0]]
    assert gap_pts                                     # 差异点清单在案
    assert adv["advice"][0]["diffs"] == gap_pts
