# src/tests/test_analyze.py
import pytest
from pydantic import ValidationError

from src.lib.analyze import (CompanyForm, judge_exposure, build_advice_prompt,
                             run_analysis, split_matches)
from src.lib.similarity import score_match, rank_matches


def base_form():
    # 欣旺达形态表单：数值对齐 test_similarity._target() 的表单侧字段
    # （E 维表单没有——CompanyForm 字段清单逐字，见 brief）
    # v2（2026-12-26）：补框架 v2 新增三字段（授权额度 30 亿/制度齐备/期货+期权），
    # 控制器裁定 A 补齐 fixture 先例
    return {"company_id": "300207.SZ", "company_name": "欣旺达电子股份有限公司",
            "main_business": "消费类锂离子电池模组研发制造",
            "direction": "买入", "lithium_dependence": "主原料",
            "lithium_cost_ratio": 0.35, "revenue_100m": 130.0,
            "cost_total_100m": 120.0, "procurement_mode": "混合",
            "notional_end_100m": 5.0, "notional_purchased_100m": 20.0,
            "futures_ratio": 0.85, "hedge_years_disclosed": 3,
            "hedge_years_required": 3, "debt_ratio": 0.58,
            "gross_margin": 0.10, "ocf_to_revenue": 0.05, "as_of": "2025",
            "authorized_notional_100m": 30.0, "hedge_system_disclosed": "齐备",
            "hedge_instruments": "期货,期权"}


def _target():
    # 与 test_similarity._target() 逐字同构（含 E 维），用于钉 Task 5 实测分流
    # v2（2026-12-26）：补 CG1/CG2/CG4 目标侧值（齐备/30÷120=0.25/期货+期权=0.5）
    return {"company_id": "300207.SZ", "commodity": "碳酸锂",
            "direction_code": "INPUT_COST", "period": "2025",
            "notional_end_100m": 5.0, "notional_purchased_100m": 20.0,
            "cost_total_100m": 120.0,
            "indicators": {"A4": "主原料", "B1": 0.35, "B2": 130.0, "B3": "混合",
                           "C3": 0.85, "C4_years_disclosed": 3, "C4_years_required": 3,
                           "D1": 0.58, "D2": 0.10, "D3": 0.05,
                           "CG1": 1.0, "CG2": 0.25, "CG4": 0.5,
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
    assert "数据说明节" in prompt                   # 仿真说明由系统节承载（v31 规则三）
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
    # _target 版 E1=0.40（手动 fixture）与 run_analysis 版（市场注入 0.1729）
    # 在反面教材内部排序差一位（德方/龙蟠换位）——同列不同序，均按实算留痕
    assert [e["company_id"] for e in split["not_referenceable"]] == \
        ["300769.SZ", "301358.SZ", "300432.SZ", "002709.SZ", "603906.SH",
         "002805.SZ"]
    # v12（框架 v2，2026-12-26）：C 维换血治理披露组 + 纸面套保调制 → 分流重构：
    # 可参照列 = 治理与结果双优（国轩/中伟/欣旺达/亿纬/宁德/新宙邦）；反面教材 =
    # 红线 hit（裕能/富临）+ 纸面套保警告（万润/龙蟠/德方/天赐/丰元：授权承诺
    # ≥板块中位 0.1873 但 C-G5≤0.2 且无实际持仓披露——占位规则待专家校准）；
    # 多氟多低相似入 background；中矿卖出端出局备查
    # v33（2026-12-29）：宁德 CG2 修正为商品口径（2025 年度商品套保合约价值上限
    # 600 亿 ÷ 成本 3448 亿 = 17.4%，真实公告来源）——此前误挂外汇口径 2240 亿
    # （占成本 65%），修正后 C-G2 贴近板块中位、得分上升，排序从第 4 升至第 3
    assert [e["company_id"] for e in split["referenceable"]] == \
        ["002074.SZ", "300919.SZ", "300750.SZ", "300014.SZ", "300207.SZ",
         "688275.SH", "300037.SZ"]
    not_ref_ids = [e["company_id"] for e in split["not_referenceable"]]
    assert not_ref_ids[1:3] == ["301358.SZ", "300432.SZ"]   # 红线反面教材（德方仿真 hit 调制后并列在前段）
    for paper in ("603906.SH", "002709.SZ", "002805.SZ"):
        e = next(x for x in split["not_referenceable"] if x["company_id"] == paper)
        assert e.get("paper_hedge_warning")                # 纸面套保标记在案
        assert "纸面套保警告" in e["reason"]
    background_ids = [e["company_id"] for e in split["background"]]
    assert "002407.SZ" in background_ids                   # 低相似 → 行业背景
    assert "002738.SZ" in background_ids                   # 中矿 coverage 不足 → 备查
    for col in ("referenceable", "not_referenceable", "background"):
        for e in split[col]:
            assert _required_entry_keys() <= set(e)
    bad = split["not_referenceable"][0]
    assert "不可参照" in bad["reason"]                     # 反面教材理由含警示语
    assert bad["reason"].find("年末覆盖率") >= 0             # 红线明细（中文）进理由（确定性拼接）
    # v12：万润已升入反面教材（治理全量可算）；INSUFFICIENT 备查代表换为中矿
    # （新入库，B1/B3/C3/D3 待转录 → coverage 不足，如实备查）
    thin = next(e for e in split["background"]
                if e["company_id"] == "002738.SZ")
    assert "INSUFFICIENT_DATA" in thin["reason"]


def test_run_analysis_injects_market_e(store):
    # v2 裁定 1：E 维是市场共享状态（方案 §4.4），表单无 E 字段，由系统从
    # market_reference 注入目标侧——匹配 coverage 不因表单缺 E 而降级
    r = run_analysis(CompanyForm(**base_form()), store,
                     llm=lambda m, **kw: "若参照裕能，则关注低配红线。")
    cov = {m["match_id"]: m["coverage"] for m in r["matches"]}
    # 欣旺达×裕能实算 3.45/5.0 = 0.69（E 参与、裕能 B1/B3/C3 null 依旧如实降级；
    # v1 锚点 0.49 系把 E 维当表单缺口，控制器 2026-12-03 裁定 1 修正）
    # v12（框架 v2）：fixture 补 CG 字段 + C 维换血四槽全可算 → 0.69→0.72；
    # 万润治理披露组全量可算 → 同为 0.72（不再 INSUFFICIENT——v2 设计目标兑现）
    assert cov["M-300207-REF-301358-2025"] == pytest.approx(0.88, abs=0.01)
    assert cov["M-300207-REF-301358-2025"] >= 0.6
    assert cov["M-300207-REF-300769-2025"] >= 0.6
    assert cov["M-300207-REF-688275-2025"] == pytest.approx(0.88, abs=0.01)
    # 注入随 exposure 返回（含 provenance），target.indicators 已带 E 值
    # v9：E1/E2 以 Wind Alice 结算价全序列重算（0.1729/0.2166），E3 保留原转录
    assert r["exposure"]["target"]["indicators"]["E1"] == 0.1729
    assert r["exposure"]["target"]["indicators"]["E3"] == -0.0289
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
    # v12（框架 v2，2026-12-26）：反面教材 = 红线 2 家（裕能/富临）+ 纸面套保
    # 警告 5 家（万润/龙蟠/德方/天赐/丰元）；可参照 = 治理与结果双优 6 家
    # （与 split_matches 版同构——表单 CG 值经 target 组装走同一条评分链路）
    # v33（2026-12-29）：宁德 CG2 修正为商品口径 600 亿（17.4%）——排序第 4→第 3；
    # 自匹配剔除生效：欣旺达 300207.SZ 本身在案例库，不再出现在可参照列
    assert [e["company_id"] for e in r["not_referenceable"]] == \
        ["300769.SZ", "301358.SZ", "300432.SZ", "002709.SZ", "603906.SH",
         "002805.SZ"]
    assert [e["company_id"] for e in r["referenceable"]] == \
        ["002074.SZ", "300919.SZ", "300750.SZ", "300014.SZ", "688275.SH",
         "300037.SZ"]
    background_ids = [e["company_id"] for e in r["background"]]
    assert "002407.SZ" in background_ids                   # 多氟多低相似 → 行业背景
    assert "002738.SZ" in background_ids                   # 中矿 coverage 不足 → 备查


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
