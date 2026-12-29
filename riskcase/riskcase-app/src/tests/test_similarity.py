# src/tests/test_similarity.py
import math

import pytest
from src.lib.similarity import (gate, norm_numeric, norm_ordinal,
                                coverage_of, dim_score, WEIGHTS, BETAS,
                                RED_LINES, red_line_status, adoption_action,
                                score_match, rank_matches, band_of)

def test_norm_numeric_anchors():
    assert norm_numeric(0.5, 0.5, 0.3) == 1.0
    assert norm_numeric(0.5, 0.8, 0.3) == pytest.approx(math.exp(-1), abs=1e-4)  # 差一个 d ≈ 0.368

def test_norm_ordinal_3level():
    assert norm_ordinal(1, 1, 3) == 1.0
    assert norm_ordinal(1, 2, 3) == 0.5
    assert norm_ordinal(1, 3, 3) == 0.0

def test_gate_rules():
    t = {"commodity": "碳酸锂", "direction_code": "INPUT_COST"}
    assert gate(t, {"commodity": "碳酸锂", "direction_code": "INPUT_COST"}) == "PASS"
    assert gate(t, {"commodity": "铜", "direction_code": "INPUT_COST"}) == "G1_FAIL"
    assert gate(t, {"commodity": "碳酸锂", "direction_code": "OUTPUT_REVENUE"}) == "G2_FAIL"

def test_gate_missing_is_fail_closed():
    # fail-closed：任一侧缺失即拦截；两侧同缺不得因 None==None 放行（审查 Important，控制器裁定）
    t = {"commodity": "碳酸锂", "direction_code": "INPUT_COST"}
    assert gate({}, {}) == "G1_FAIL"  # 两侧全缺 → 首门 G1 拦截
    assert gate(t, {"direction_code": "INPUT_COST"}) == "G1_FAIL"  # 案例侧 commodity 缺失
    assert gate({"direction_code": "INPUT_COST"}, t) == "G1_FAIL"  # 目标侧 commodity 缺失
    assert gate({"commodity": "碳酸锂"}, {"commodity": "碳酸锂"}) == "G2_FAIL"  # direction_code 缺失

def test_missing_indicator_reweights():
    # v2 C 维（框架 v2 §2.1 β：CG2 0.45 / CG3 0.25 / CG1 0.20 / CG4 0.10）：
    # CG1 缺失，CG2=0.5(β0.45)、CG3=1.0(β0.25)、CG4=1.0(β0.10)
    # → (0.45×0.5 + 0.25×1.0 + 0.10×1.0)/(0.45+0.25+0.10) = 0.575/0.80 = 0.71875
    s = dim_score({"CG1": None, "CG2": 0.5, "CG3": 1.0, "CG4": 1.0}, BETAS["C"])
    assert s == pytest.approx(0.71875)

def test_zero_denominator_coverage_zero():
    assert coverage_of({"CG1": None}, BETAS["C"]) == 0.0

def test_weights_pinned():
    assert WEIGHTS == {"A": 0.32, "B": 0.20, "C": 0.28, "D": 0.10, "E": 0.10}

# ---------------------------------------------------------------------------
# 红线状态与采纳矩阵（Task 4）
# ---------------------------------------------------------------------------

def test_red_line_mixed_sources_fail_closed():
    # v6 分级（控制器 2026-12-03 裁定）：REAL-hit 条目 + DEMO 条目混合 →
    # unknown——仿真数据不得翻转真实企业的红线结论。原
    # test_red_line_rejects_simulated_source 的"任一仿真即 unknown"按裁定
    # 收窄为混合档 fail-closed（全仿真条目照算见
    # test_red_line_all_simulated_computes）；此处 DEMO 条目在前，兼验与
    # 条目顺序无关
    yearly = [
        {"year": 2025, "c1": 0.5, "c2": 1.0, "zero_disclosed": False,
         "source_type": "DEMO_ASSUMPTION"},
        {"year": 2024, "c1": 0.004, "c2": 0.5, "zero_disclosed": False, "source_type": "REAL"},
    ]
    assert red_line_status(yearly) == "unknown"

def test_red_line_all_simulated_computes():
    # v6 分级（控制器 2026-12-03 裁定）：全部条目 DEMO_ASSUMPTION → 照算
    # 红线（整档仿真是自洽模拟叙事，红线结论随配对结果的 source_type 语境
    # 被上层披露）；C1 0.4% < 1% 低配线 → hit
    yearly = [{"year": 2025, "c1": 0.004, "c2": 0.5, "zero_disclosed": False,
               "source_type": "DEMO_ASSUMPTION"}]
    assert red_line_status(yearly) == "hit"

def test_yu_2025_hit():
    yearly = [{"year": 2025, "c1": 0.004, "c2": 0.042, "zero_disclosed": False,
               "source_type": "REAL"}]
    assert red_line_status(yearly) == "hit"       # C1 0.4% < 1%

def test_wanrun_any_year_hit():
    yearly = [
        {"year": 2023, "c1": None, "c2": None, "zero_disclosed": True,  "source_type": "REAL"},
        {"year": 2024, "c1": 0.14, "c2": 0.60, "zero_disclosed": False, "source_type": "REAL"},
    ]
    assert red_line_status(yearly) == "hit"       # 2023 真实零 → 任一年触线整体 hit

def test_boundary_values_are_clear():
    yearly = [{"year": 2025, "c1": 0.01, "c2": 0.02, "zero_disclosed": False,
               "source_type": "REAL"}]
    assert red_line_status(yearly) == "clear"     # 严格不等式，等于红线值归 clear

def test_all_unknown():
    yearly = [{"year": 2025, "c1": None, "c2": None, "zero_disclosed": False,
               "source_type": "REAL"}]
    assert red_line_status(yearly) == "unknown"

def test_adoption_matrix():
    assert adoption_action("高相似", "hit") == "反面教材，列入案例记录首位"
    assert adoption_action("中相似", "clear") == "正面参考，列入案例记录"
    assert adoption_action("高相似", "unknown") == "列入案例记录，参照边界注明质量未定级"
    assert adoption_action("低相似", "clear") == "行业背景参考"

def test_red_lines_pinned():
    # v29（2026-12-27 负责人裁定）：超配线下调 150%→20%/300%→40%
    assert RED_LINES == {"c1_low": 0.01, "c2_low": 0.02, "c1_high": 0.20, "c2_high": 0.40}

def test_simulated_overrides_real_hit():
    # v6 分级下的混合档 fail-closed，与条目顺序无关（控制器 2026-12-03 裁定：
    # REAL 条目在前亦整体 unknown，真实年触线也不放行——审查追加护栏，
    # 仿 Task 3 fail-closed 先例）
    yearly = [
        {"year": 2024, "c1": 0.004, "c2": 0.5, "zero_disclosed": False, "source_type": "REAL"},
        {"year": 2025, "c1": 0.5, "c2": 1.0, "zero_disclosed": False,
         "source_type": "DEMO_ASSUMPTION"},
    ]
    assert red_line_status(yearly) == "unknown"

def test_empty_yearly_unknown():
    # 零年度数据 → 无法判定（fail-closed，"全部可算"不成立于空集）
    assert red_line_status([]) == "unknown"

def test_partial_computable_touching_is_hit():
    # 方案 §4.4：unknown 仅当"仅一项可算且未触线"——可算项触线即该年 hit，
    # 缺失项不能掩盖已检出的触线
    yearly = [{"year": 2024, "c1": None, "c2": 0.01, "zero_disclosed": False,
               "source_type": "REAL"}]
    assert red_line_status(yearly) == "hit"   # C2 1% < 2% 触低配线

def test_partial_computable_untouched_is_unknown():
    # 仅一项可算且未触线，另一项无法排除触线 → unknown
    yearly = [{"year": 2024, "c1": None, "c2": 0.30, "zero_disclosed": False,
               "source_type": "REAL"}]
    assert red_line_status(yearly) == "unknown"

# ---------------------------------------------------------------------------
# 单配对编排与排序（Task 5）
# ---------------------------------------------------------------------------

def _target():
    # notional/cost 三字段系 user-provided 目标侧字段，形态对齐 Task 9
    # CompanyForm（计划 fixture 缺陷修正：控制器 2026-12-01 裁定 A——该三项
    # 是企业填表必填项，真实演示输入必然携带；缺它们则目标侧 C1/C2 不可现算）
    return {"company_id": "300207.SZ", "commodity": "碳酸锂",
            "direction_code": "INPUT_COST", "period": "2025",
            "notional_end_100m": 5.0, "notional_purchased_100m": 20.0,
            "cost_total_100m": 120.0,
            "indicators": {"A4": "主原料", "B1": 0.35, "B2": 130.0, "B3": "混合",
                           "C3": 0.85, "C4_years_disclosed": 3, "C4_years_required": 3,
                           "D1": 0.58, "D2": 0.10, "D3": 0.05,
                           "CG1": 1.0, "CG2": 0.25, "CG4": 0.5,
                           "E1": 0.40, "E2": 0.54, "E3": -0.05}}

def test_score_match_demo_path(store):
    case = next(c for c in store["companies"] if c["company_id"] == "301358.SZ")
    m = score_match(_target(), case, store)
    assert m["gate_result"] == "PASS"
    # 原 0.88（4.4/5.0，仅 A3 缺）系计划双重假设失真：①假设裕能指标全有值，
    # 真实转录 B1/B3/C3 为 null；②计划 fixture 漏目标侧 notional/cost 三字段。
    # 按方案 §4.6 严格口径（两侧都有值才参与 coverage）+ 控制器裁定 A 补齐
    # fixture 后实算 3.45/5.0 = 0.69（方案 > 计划锚点，仿 Task 3 的 0.75 修正先例）
    # v6 扩库后 coverage 不变：可算指标集合由两侧 null 形态决定，与 d 极差无关
    # v12（框架 v2）：fixture 补 CG 字段 + C 维换血四槽全可算 → 0.69→0.72
    assert m["coverage"] == pytest.approx(0.88, abs=0.01)   # v16 键归一后 CG 槽全可算
    # 原 0.7603 系 3 家库口径，扩库后按新极差实算修正（v6）：库扩至 8 家
    # （新增 5 条 DEMO_ASSUMPTION 档案，控制器裁定 2），数值型指标 d 改取
    # 扩库后极差（B1 0.36、B2 324.2477、C3 0.78、D1 0.3356、D2 0.1518、
    # D3 0.1447、E3 0.03；C4 恒用回退 0.10——C4 是现算比值，不在 _d_for
    # 取值口径内），C 维 s 与总分相应重算 → 0.8117
    # v7 扩库（2026-12-08 负责人指令：+5 家真实套保核验企业
    # 300207/300014/300750/300919/002074，财务指标仿真并标注）→
    # _d_for 极差再更新：B1 0.36→0.45、B2 324.247683→3978.0、
    # D2 0.1518→0.1718（D1/D3/E3 不变）；coverage 0.69 不变，
    # 总分按新极差实算 0.8117→0.8986（同 Task 3/6 注释留痕先例）
    # v8（2026-12-16）：WIND 真实财务入库（亿纬/宁德/中伟/国轩/德方 FY2021-2025），
    # 5 家 B2/D1/D2 真实值替代仿真 → d 极差微调，总分 0.8986→0.8998
    # v10（2026-12-22）：E3 基差率以 Wind EDB 隆众现货 × LC 主力结算重算
    # （-0.04→-0.0289，2025-12-31 口径），总分 0.8998→0.8980
    # v11（2026-12-26）：案例库纯净化+扩至 15 家（5 家 WIND 真实财务序列补齐、
    # 天赐/中矿入库）→ d 极差再重估，总分 0.8980→0.9004（按实算留痕）
    # v12（2026-12-26 框架 v2）：C 维换血治理披露组（CG1-CG4）+ fixture 补
    # CG 字段 → coverage 0.69→0.72（C 维四槽全可算），总分 0.9004→0.8751→0.8842（v12b：D3 现金流补齐）→0.8902→0.8696（v12d：B1 仿真占位 10 家——coverage 0.78→0.88，全指标可算；分数微降因 B1 距离折算）
    assert m["coverage"] == pytest.approx(0.88, abs=0.01)   # v16 键归一后 CG 槽全可算
    assert m["total_score"] == pytest.approx(0.8590, abs=1e-3)
    assert m["red_line_status"] == "hit"                    # 裕能 C1 0.4%（金标准红线保留）
    assert m["action"] == "反面教材，列入案例记录首位"
    assert set(m["indicator_values"]) >= {"CG1", "CG2", "CG3", "CG4"}
    assert m["indicator_values"]["CG2"]["source_ids"]       # 治理指标带出处

def test_rank_matches_order():
    m_bad  = {"action": "正面参考，列入案例记录",       "band": "中相似", "total_score": 0.70, "coverage": 0.9}
    m_worse = {"action": "反面教材，列入案例记录首位",  "band": "高相似", "total_score": 0.80, "coverage": 0.9}
    m_thin = {"action": "正面参考，列入案例记录",       "band": "高相似", "total_score": 0.80, "coverage": 0.5}
    ranked = rank_matches([m_bad, m_thin, m_worse])
    assert ranked[0]["action"].startswith("反面教材")       # 反面教材置首
    assert ranked[-1] is m_thin and ranked[-1]["insufficient"] is True  # coverage 不足尾置

def test_score_match_wanrun_null_notional_degrades(store):
    # 控制器裁定 4（v2 语义更新）：万润 notional 全 null（真实数据缺口）。
    # v1：C1/C2 不可现算 → coverage 0.35 INSUFFICIENT、拒出参照列。
    # v2（框架 v2 §6）：C1/C2 退居红线金标准（不再占评分槽），万润治理披露组
    # 全量可算（授权 30 亿/制度/连续/工具）→ 主评分层完整、不再触发
    # INSUFFICIENT_DATA——这正是 v2 换血的设计目标。
    # 红线仍 unknown（deriv_notes 名义金额 null → 无可算年度 fail-closed），
    # 缺口如实，禁止插补。
    case = next(c for c in store["companies"] if c["company_id"] == "688275.SH")
    m = score_match(_target(), case, store)
    assert m["gate_result"] == "PASS"
    assert set(m["indicator_values"]) >= {"CG1", "CG2", "CG3", "CG4"}
    assert m["indicator_values"]["CG2"]["s"] is not None   # 治理评分全量可算
    assert m["red_line_status"] == "unknown"               # 金标准缺 → fail-closed unknown
    assert m["coverage"] >= 0.6                            # 不再 INSUFFICIENT（v2 目标兑现）

def test_band_thresholds_pinned():
    # 分档阈值是登记参数（方案 §4.7）：S ≥ 0.75 高 / 0.55–0.75 中 /
    # 0.35–0.55 低（仅行业背景）/ < 0.35 出局
    assert band_of(0.75) == "高相似"
    assert band_of(0.7499) == "中相似"
    assert band_of(0.55) == "中相似"
    assert band_of(0.5499) == "低相似"
    assert band_of(0.35) == "低相似"
    assert band_of(0.3499) == "出局"
    assert band_of(0.80) == "高相似"
