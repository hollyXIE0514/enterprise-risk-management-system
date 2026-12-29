"""C-G5 结果代理计算测试（框架 v2 §3）：波动率 / 分段线性 / 缺口纪律。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.lib.c_governance import (  # noqa: E402
    CG5_BAD_LINE_PP, CG5_Q25_FALLBACK, CG5_NEGATIVE_PENALTY_CAP,
    CG5_NEGATIVE_PENALTY_ENABLE, _score_from_vol, cg5_vol_mad,
    compute_cg5_block,
)


# ── 波动率（MAD 口径） ──

def test_vol_mad_basic():
    # 德方形态（剧烈）：Δ|32, 10.8, 7.9, 8.6| → MAD = 14.825pp
    years = {2021: 0.35, 2022: 0.03, 2023: -0.078, 2024: -0.157, 2025: -0.071}
    vol = cg5_vol_mad(years)
    assert vol == pytest.approx(14.825, abs=0.001)


def test_vol_mad_stable():
    years = {2021: 0.18, 2022: 0.17, 2023: 0.18, 2024: 0.16, 2025: 0.17}
    assert cg5_vol_mad(years) == pytest.approx(1.25, abs=0.01)


def test_vol_mad_insufficient():
    assert cg5_vol_mad({2025: 0.10}) is None
    assert cg5_vol_mad({2024: 0.10, 2025: 0.12}) is None


# ── 分段线性得分 ──

def test_score_segmented():
    assert _score_from_vol(0.5, 1.18) == 1.0          # ≤ q25 封顶
    assert _score_from_vol(8.0, 1.18) == 0.0          # 坏线归零
    mid = _score_from_vol((1.18 + 8.0) / 2, 1.18)
    assert mid == pytest.approx(0.5, abs=0.01)        # 中点 = 0.5


# ── 板块计算 ──

def _fin(cid, gms, source="REAL"):
    return [{"company_id": cid, "year": 2021 + i, "gross_margin": g,
             "source_type": source} for i, g in enumerate(gms)]


def test_block_scores_and_baseline():
    fin = (_fin("A", [0.18, 0.17, 0.18, 0.16, 0.17])           # 稳 1.25pp
           + _fin("B", [0.35, 0.03, -0.078, -0.157, -0.071])    # 剧烈 11.01pp
           + _fin("C", [0.10, 0.10, 0.11, 0.10, 0.10])          # 极稳 0.5pp
           + _fin("D", [0.20, 0.14, 0.10, 0.09, 0.08])          # 中等 3.0pp
           + _fin("E", [0.05, 0.05, 0.06], source="DEMO_ASSUMPTION"))  # 仿真不参与
    out = compute_cg5_block(fin)
    assert out["E"]["available"] is False                      # 仿真序列缺口
    assert out["C"]["score"] == 1.0                            # 最低波动封顶
    assert out["B"]["score"] == 0.0                            # ≥8pp 归零
    assert 0.0 < out["D"]["score"] < 1.0
    q25_used = out["A"]["q25_used"]
    assert 0 < q25_used <= 1.25                                # 板块内生 q25
    # 基准只由 REAL 序列企业构成（4 家），DEMO 不影响 q25


def test_block_q25_fallback_small_library():
    fin = (_fin("A", [0.18, 0.17, 0.18, 0.16, 0.17])
           + _fin("B", [0.05, 0.05, 0.05]))
    out = compute_cg5_block(fin)
    assert out["A"]["q25_used"] == CG5_Q25_FALLBACK            # <4 家降级固定占位
    assert "不足 4 家" in out["A"]["q25_source"]


def test_honest_gap_note():
    out = compute_cg5_block(_fin("X", [0.10], source="REAL"))
    assert out["X"]["available"] is False
    assert "不硬算" in out["X"]["note"]


def test_negative_penalty_default_off():
    fin = _fin("A", [0.35, 0.03, -0.078, -0.157, -0.071])
    out = compute_cg5_block(fin)
    assert CG5_NEGATIVE_PENALTY_ENABLE is False                # 登记默认关闭
    assert out["A"]["penalized_negative"] is False             # 未加罚（占位参数待专家）
    assert CG5_NEGATIVE_PENALTY_CAP == 0.6


def test_bad_line_registered_value():
    assert CG5_BAD_LINE_PP == 8.0                              # 复用效果验证登记阈值
