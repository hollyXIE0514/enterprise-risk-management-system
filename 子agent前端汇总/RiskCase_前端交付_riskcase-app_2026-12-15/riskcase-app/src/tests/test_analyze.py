# src/tests/test_analyze.py
import pytest
from pydantic import ValidationError

from src.lib.analyze import (CompanyForm, judge_exposure, build_advice_prompt,
                             run_analysis, split_matches)
from src.lib.similarity import score_match, rank_matches


def base_form():
    # 欣旺达形态表单：数值对齐 test_similarity._target() 的表单侧字段
    # （E 维表单没有——CompanyForm 字段清单逐字，见 brief）
    return {"company_id": "300207.SZ", "company_name": "欣旺达电子股份有限公司",
            "main_business": "消费类锂离子电池模组研发制造",
            "direction": "买入", "lithium_dependence": "主原料",
            "lithium_cost_ratio": 0.35, "revenue_100m": 130.0,
            "cost_total_100m": 120.0, "procurement_mode": "混合",
            "notional_end_100m": 5.0, "notional_purchased_100m": 20.0,
            "futures_ratio": 0.85, "hedge_years_disclosed": 3,
            "hedge_years_required": 3, "debt_ratio": 0.58,
            "gross_margin": 0.10, "ocf_to_revenue": 0.05, "as_of": "2025"}


def _target():
    # 与 test_similarity._target() 逐字同构（含 E 维），用于钉 Task 5 实测分流
    return {"company_id": "300207.SZ", "commodity": "碳酸锂",
            "direction_code": "INPUT_COST", "period": "2025",
            "notional_end_100m": 5.0, "notional_purchased_100m": 20.0,
            "cost_total_100m": 120.0,
            "indicators": {"A4": "主原料", "B1": 0.35, "B2": 130.0, "B3": "混合",
                           "C3": 0.85, "C4_years_disclosed": 3, "C4_years_required": 3,
                           "D1": 0.58, "D2": 0.10, "D3": 0.05,
                           "E1": 0.40, "E2": 0.54, "E3": -0.05}}


# ---------------------------------------------------------------------------
# brief Step 1 四测试（逐字）
# ---------------------------------------------------------------------------

def test_form_rejects_bad_direction():
    with pytest.raises(ValidationError):
        CompanyForm(**{**base_form(), "direction": "套利"})


def test_judge_exposure_direction_and_redline():
    exp = judge_exposure(CompanyForm(**base_form()))
    assert exp["direction_code"] == "INPUT_COST"


def test_advice_prompt_carries_rules_and_details(store):
    analysis = {"exposure": {"direction_code": "INPUT_COST"},
                "matches": [score_match(_target(),
                            next(c for c in store["companies"] if c["company_id"] == "301358.SZ"),
                            store)]}
    prompt = build_advice_prompt(analysis)
    assert "若" in prompt and "则" in prompt        # 条件句式要求
    assert "DEMO_ASSUMPTION" in prompt               # 虚拟数据提及要求
    assert "indicator_values" in prompt              # 结构化明细随 prompt 传入


def test_run_analysis_flags_fabricated_number(store):
    fake_llm = lambda messages, **kw: "建议参照裕能的披露形式，额外可考虑融资 500 亿元"  # 500 不在明细
    result = run_analysis(CompanyForm(**base_form()), store, llm=fake_llm)
    assert result["advice"].find("未核验") >= 0      # 数字一致性拦截生效


# ---------------------------------------------------------------------------
# judge_exposure：方向映射、目标自身红线、同构 target dict
# ---------------------------------------------------------------------------

def test_judge_exposure_sell_direction_maps_output_revenue():
    exp = judge_exposure(CompanyForm(**{**base_form(), "direction": "卖出"}))
    assert exp["direction_code"] == "OUTPUT_REVENUE"


def test_judge_exposure_redline_clear_from_form_numbers():
    # C1 = 5/120 = 4.17%、C2 = 20/120 = 16.67%，均在常态带内 → clear
    exp = judge_exposure(CompanyForm(**base_form()))
    assert exp["red_line_status"] == "clear"
    assert exp["c1"] == pytest.approx(5.0 / 120.0)
    assert exp["c2"] == pytest.approx(20.0 / 120.0)


def test_judge_exposure_redline_hit_on_low_c1():
    # C1 = 0.5/120 = 0.42% < 1% 低配线 → hit（自报数据允许判定，设计 §10-1）
    form = {**base_form(), "notional_end_100m": 0.5}
    assert judge_exposure(CompanyForm(**form))["red_line_status"] == "hit"


def test_judge_exposure_redline_unknown_when_notional_missing():
    # notional 缺 → c1/c2 均不可现算 → fail-closed unknown（裁定 2）
    form = {**base_form(), "notional_end_100m": None, "notional_purchased_100m": None}
    exp = judge_exposure(CompanyForm(**form))
    assert exp["red_line_status"] == "unknown"
    assert any("名义金额" in g for g in exp["data_gaps"])


def test_judge_exposure_target_is_task5_shape():
    # 同构 _target()：C1/C2 现算源三字段原样进 dict；E 维此处为 None——
    # judge_exposure 无 store 形参，E 是市场共享状态，注入在 run_analysis
    # 从 market_reference 完成（v2 裁定 1，见 test_run_analysis_injects_market_e）
    t = judge_exposure(CompanyForm(**base_form()))["target"]
    assert t["commodity"] == "碳酸锂"
    assert t["direction_code"] == "INPUT_COST"
    assert t["period"] == "2025"
    assert t["notional_end_100m"] == 5.0
    assert t["notional_purchased_100m"] == 20.0
    assert t["cost_total_100m"] == 120.0
    assert t["indicators"]["A4"] == "主原料"
    assert t["indicators"]["B1"] == 0.35
    assert t["indicators"]["B3"] == "混合"
    assert t["indicators"]["C4_years_disclosed"] == 3
    assert t["indicators"]["C4_years_required"] == 3
    assert t["indicators"]["D1"] == 0.58
    assert t["indicators"]["E1"] is None and t["indicators"]["E2"] is None \
        and t["indicators"]["E3"] is None


# ---------------------------------------------------------------------------
# build_advice_prompt：输入纪律（不含公告原文）
# ---------------------------------------------------------------------------

def test_advice_prompt_excludes_announcement_quotes(store):
    # 可审计纪律：prompt 只含结构化明细，任何 source_quote 原文不得进 prompt
    analysis = {"exposure": judge_exposure(CompanyForm(**base_form())),
                "matches": [score_match(_target(), c, store)
                            for c in store["companies"]],
                "data_gaps": ["示例缺口"]}
    prompt = build_advice_prompt(analysis)
    quotes = []
    for row in store.get("deriv_notes", []):
        if row.get("source_quote"):
            quotes.append(row["source_quote"])
    for row in store.get("financials", []):
        q = row.get("source_quote")
        if isinstance(q, dict):
            quotes.extend(str(v) for v in q.values())
        elif q:
            quotes.append(q)
    assert quotes, "store 应含原文引文（防测试空转）"
    for q in quotes:
        assert q not in prompt


# ---------------------------------------------------------------------------
# 分流三分（裁定 5）：反面教材 / 正面参考与未定级 / 行业背景
# ---------------------------------------------------------------------------

def _required_entry_keys():
    return {"company_id", "company_name", "band", "total_score",
            "red_line_status", "action", "reason"}


def test_split_matches_follows_task5_trio(store):
    # 原 ["301358.SZ"] / ["300769.SZ"] 两列断言系 3 家库口径，扩库后按新极差
    # 实算修正（v6）：库扩至 8 家（5 条 DEMO 档案，控制器裁定 2）。Task 5
    # 实测分流（E 维齐备的 _target()）：裕能 hit（0.8117）+ 富临
    # zero_disclosed 真实零触低配线 hit（0.8033）→ 反面教材 →
    # not_referenceable（同级按总分降序）；德方 unknown 未定级（0.961）+
    # 龙蟠/丰元 clear 正面参考（0.9261/0.9083）+ 新宙邦 clear 正面参考
    # （0.6303）→ referenceable（同级按总分降序）；多氟多低相似（0.4722）
    # → 行业背景 background；万润 coverage 0.35 INSUFFICIENT → 不入两列
    # （background 备查）
    ranked = rank_matches([score_match(_target(), c, store)
                           for c in store["companies"]])
    split = split_matches(ranked, store)
    assert [e["company_id"] for e in split["not_referenceable"]] == \
        ["301358.SZ", "300432.SZ"]
    assert [e["company_id"] for e in split["referenceable"]] == \
        ["300769.SZ", "603906.SH", "002805.SZ", "300037.SZ"]
    two_cols = [e["company_id"] for e in split["referenceable"]
                + split["not_referenceable"]]
    assert "688275.SH" not in two_cols                     # INSUFFICIENT 不入两列
    background_ids = [e["company_id"] for e in split["background"]]
    assert "688275.SH" in background_ids
    assert "002407.SZ" in background_ids                   # 低相似 → 行业背景
    for new_id in ("300014.SZ", "300750.SZ", "300919.SZ", "002074.SZ"):
        assert new_id in background_ids                    # v7 新增 5 家 → 行业背景
        # （300207.SZ 欣旺达演示期临时出库；expand 脚本回库后恢复 5 家断言）
    for col in ("referenceable", "not_referenceable", "background"):
        for e in split[col]:
            assert _required_entry_keys() <= set(e)
    bad = split["not_referenceable"][0]
    assert "不可参照" in bad["reason"]                     # 反面教材理由含警示语
    assert bad["reason"].find("C1=") >= 0                  # 红线明细进理由（确定性拼接）
    thin = next(e for e in split["background"]
                if e["company_id"] == "688275.SH")
    assert "INSUFFICIENT_DATA" in thin["reason"]


def test_run_analysis_injects_market_e(store):
    # v2 裁定 1：E 维是市场共享状态（方案 §4.4），表单无 E 字段，由系统从
    # market_reference 注入目标侧——匹配 coverage 不因表单缺 E 而降级
    r = run_analysis(CompanyForm(**base_form()), store,
                     llm=lambda m, **kw: "若参照裕能，则关注低配红线。")
    cov = {m["match_id"]: m["coverage"] for m in r["matches"]}
    # 欣旺达×裕能实算 3.45/5.0 = 0.69（E 参与、裕能 B1/B3/C3 null 依旧如实降级；
    # v1 锚点 0.49 系把 E 维当表单缺口，控制器 2026-12-03 裁定 1 修正）
    assert cov["M-300207-REF-301358-2025"] == pytest.approx(0.69, abs=0.01)
    assert cov["M-300207-REF-301358-2025"] >= 0.6
    assert cov["M-300207-REF-300769-2025"] >= 0.6
    # 万润 notional 全 null 维持 INSUFFICIENT，缺口如实
    assert cov["M-300207-REF-688275-2025"] == pytest.approx(0.35, abs=0.01)
    # 注入随 exposure 返回（含 provenance），target.indicators 已带 E 值
    assert r["exposure"]["target"]["indicators"]["E1"] == 0.186
    assert r["exposure"]["target"]["indicators"]["E3"] == -0.04
    assert r["exposure"]["market_reference"]["source_type"] == "REAL"
    assert not any("E 维" in g and "未收集" in g for g in r["data_gaps"])


def test_run_analysis_form_run_restores_task5_trio(store):
    # E 注入后的表单形态 run（coverage 0.69/0.35/0.74/0.88）：原
    # ["301358.SZ"] / ["300769.SZ"] 断言系 3 家库口径，扩库后按新极差实算
    # 修正（v6）：裕能 hit（0.8397）+ 富临 zero_disclosed 真实零 hit
    # （0.8257）→ not_referenceable；德方 unknown 未定级（0.9331）+ 龙蟠/
    # 丰元/新宙邦 clear 正面参考（0.9321/0.9237/0.6147，market E 注入后
    # 实算）→ referenceable；万润 INSUFFICIENT → 不入两列（background 备
    # 查）；多氟多低相似（0.4490）→ background
    r = run_analysis(CompanyForm(**base_form()), store,
                     llm=lambda m, **kw: "若参照裕能，则关注低配红线。")
    assert [e["company_id"] for e in r["not_referenceable"]] == \
        ["301358.SZ", "300432.SZ"]
    # v7 扩库（13 家，2026-12-08）d 极差再更新 → 可参照列内排序微调：
    # 龙蟠 603906 升至首位；新增 5 家真实套保核验企业（300207/300014/
    # 300750/300919/002074，财务仿真并标注）因相似度不足进入 background
    assert [e["company_id"] for e in r["referenceable"]] == \
        ["603906.SH", "300769.SZ", "002805.SZ", "300037.SZ"]
    two_cols = [e["company_id"] for e in r["referenceable"]
                + r["not_referenceable"]]
    assert "688275.SH" not in two_cols
    background_ids = [e["company_id"] for e in r["background"]]
    assert "688275.SH" in background_ids
    assert "002407.SZ" in background_ids                   # 低相似 → 行业背景
    for new_id in ("300014.SZ", "300750.SZ", "300919.SZ", "002074.SZ"):
        assert new_id in background_ids                    # v7 新增 5 家 → 行业背景
        # （300207.SZ 欣旺达演示期临时出库；expand 脚本回库后恢复 5 家断言）


# ---------------------------------------------------------------------------
# run_analysis：输出包结构、四规则进 system、合规建议不加未核验标注
# ---------------------------------------------------------------------------

def test_run_analysis_structure_and_system_rules(store):
    seen = {}

    def fake_llm(messages, **kw):
        seen["messages"] = messages
        return "若价格上行，则成本端压力可参照裕能情形关注。"

    r = run_analysis(CompanyForm(**base_form()), store, llm=fake_llm)
    assert {"exposure", "matches", "referenceable", "not_referenceable",
            "advice", "data_gaps", "background"} <= set(r)
    msgs = seen["messages"]
    assert msgs[0]["role"] == "system"
    assert "只依据明细，数字照读不许增删改" in msgs[0]["content"]
    assert "DEMO_ASSUMPTION" in msgs[0]["content"]
    assert "暂无数据" in msgs[0]["content"]
    assert r["advice"].find("未核验") < 0            # 合规建议不追加标注
    assert r["exposure"]["red_line_status"] == "clear"
