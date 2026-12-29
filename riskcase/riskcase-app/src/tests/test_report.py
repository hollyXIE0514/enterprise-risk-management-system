"""report.py 双读者渲染测试（2026-12-03 负责人需求：结论一致、表述分层）。"""
from src.lib.report import render_report

RESULT = {
    "exposure": {"company_name": "欣旺达电子股份有限公司", "company_id": "300207.SZ",
                 "as_of": "2025", "commodity": "碳酸锂", "direction": "买入",
                 "direction_code": "INPUT_COST", "c1": 0.0417, "c2": 0.1667,
                 "red_line_status": "clear"},
    "matches": [],
    "referenceable": [{"company_name": "德方纳米", "company_id": "300769.SZ",
                       "band": "高相似", "total_score": 0.9331,
                       "red_line_status": "unknown",
                       "reason": "高相似但红线状态 unknown（C1/C2 不可现算：名义金额未披露），"
                                 "质量未定级，参照前须核对原始披露"}],
    "not_referenceable": [
        {"company_name": "湖南裕能新能源电池材料股份有限公司", "company_id": "301358.SZ",
         "band": "高相似", "total_score": 0.8397, "red_line_status": "hit",
         "reason": "高相似且红线状态 hit（C1=0.004 低于低配线、C2=0.0416 低于低配线），"
                   "套保操作触红线——不可参照其操作，作反面教材警示"},
        {"company_name": "富临精工股份有限公司", "company_id": "300432.SZ",
         "band": "高相似", "total_score": 0.8257, "red_line_status": "hit",
         "reason": "高相似且红线状态 hit（C1=0 低于低配线、C2=0 低于低配线），"
                   "套保操作触红线——不可参照其操作，作反面教材警示"}],
    "background": [{"company_name": "多氟多新材料股份有限公司", "company_id": "002407.SZ",
                    "band": "低相似", "total_score": 0.449, "red_line_status": "clear",
                    "reason": "低相似（红线状态 clear）——相似度不足，仅作行业背景参考，"
                              "不构成可参照案例"}],
    "advice": "建议：从裕能的教训看……", "data_gaps": ["案例方 德方纳米：C1/C2 名义金额未披露"],
    "strategy_learning": {
        "advice": [
            {"role": "标杆结构（向它学什么）", "company": "德方纳米", "label": "制度化稳健型",
             "structure": {}, "diffs": [], "practices": [],
             "wording": "向德方纳米学习：覆盖结构制度化执行"},
            {"role": "反面结构（避免什么）", "company": "湖南裕能", "label": "纸面承诺型",
             "why": "授权与执行脱节", "wording": "避免湖南裕能：授权与执行脱节"},
        ]},
}


def test_analyst_keeps_codes_and_verdicts():
    out = render_report(RESULT, "analyst")
    assert "成本端（买入套保）" in out                # 方向代码中文化（v14）
    assert "覆盖率（期末期货持仓名义金额" in out        # v26 覆盖率定义
    assert "缺口" in out
    # v25：清单三节移除——反面教材由套保策略学习/建议承载
    assert "反面教材" not in out
    assert "套保策略" in out


def test_boss_drops_codes_keeps_verdicts_and_numbers():
    out = render_report(RESULT, "boss")
    assert "您的企业套保风险快报" in out
    assert "不可参照" in out
    assert "披露与操作形式" in out    # 德方 unknown → 未定级表述（fixture 口径）
    assert "套保覆盖为零" in out          # 富临零建仓的经营者表述
    assert "挡不住损失" in out        # 裕能低覆盖的经营者表述
    assert "0.4%" in out              # 数字同源：C1=0.004 换算百分比
    assert "84%" in out               # 数字同源：总分 0.8397 换算相似度
    assert "INPUT_COST" not in out    # 指标代码不出现在 boss 版
    assert "C1=" not in out and "band=" not in out
    assert "C1/C2" not in out         # 缺口行同样白话化（套保覆盖程度与动用力度）


def test_unknown_audience_raises():
    import pytest
    with pytest.raises(ValueError):
        render_report(RESULT, "boss2")


# ---------------------------------------------------------------------------
# 风险量化节（2026-12-23）：数字直读 risk_quant，报告层零计算
# ---------------------------------------------------------------------------

RQ = {
    "available": True,
    "price_meta": {"days": 595, "source": "Wind Alice"},
    "b1": 0.65, "revenue_yi": 100.0, "lithium_cost_yi": 52.0,
    "lc_vol_annual": 0.3393, "net_ratio": 0.9938,
    "sensitivity": [
        {"price_change": 0.3, "label": "+30%", "cost_impact_yi": 15.6,
         "gm_impact_pp": -15.6, "net_cost_impact_yi": 15.5, "net_gm_impact_pp": -15.5},
        {"price_change": -0.3, "label": "-30%", "cost_impact_yi": -15.6,
         "gm_impact_pp": 15.6, "net_cost_impact_yi": -15.5, "net_gm_impact_pp": 15.5}],
    "scenario_replay": [
        {"year": "2025", "price_change": 0.559, "label": "+55.9%",
         "window": "2025-01-02→2025-12-31", "cost_impact_yi": 29.09,
         "gm_impact_pp": -29.09, "net_cost_impact_yi": 28.91, "net_gm_impact_pp": -28.91}],
    "notes": ["静态口径：以填报期营业成本与收入为基数线性测算"],
}


def test_analyst_quant_section_and_renumber():
    out = render_report(RESULT, "analyst", risk_quant=RQ)
    assert "【二、风险量化】（确定性测算）" in out
    assert "33.9%" in out and "+30%" in out and "29.09" in out
    assert "剩余敞口占全额影响的" in out
    # 编号收缩正确：量化节插入后清单节顺延
    assert "【三、套保策略】" in out and "【五、缺口声明】" in out


def test_analyst_without_quant_keeps_legacy_numbering():
    out = render_report(RESULT, "analyst")
    assert "风险量化" not in out or "传导至风险量化" in out   # v25 箭头行含节名
    assert "【四、缺口声明】" in out   # v25 编号：一敞口/二量化(箭头)/三策略学习/四建议/四缺口


def test_analyst_quant_unavailable_shows_gap():
    rq = {"available": False, "note": "碳酸锂成本占比（B1）未填报",
          "lc_vol_annual": 0.3393, "price_meta": {"days": 595, "source": "Wind Alice"}}
    out = render_report(RESULT, "analyst", risk_quant=rq)
    assert "敏感性测算不可算" in out and "33.9%" in out


def test_boss_quant_plain_language():
    out = render_report(RESULT, "boss", risk_quant=RQ)
    assert "价格波动对您的影响" in out
    assert "被压缩 15.6 个百分点" in out   # 涨价行：压缩值取绝对值（不许出现"-15.6"）
    assert "改善 15.6 个百分点" in out     # 跌价行：改善值取绝对值
    assert "55.9%" in out               # 历史情景数字（单百分号，label 复用）
    assert "%%" not in out
    assert "0.62%" in out               # 套保覆盖白话（1 - 0.9938）
    assert "未被对冲" in out
    # boss 版纪律：指标代码与线值串不得出现
    assert "C1=" not in out and "band=" not in out


def test_boss_quant_unavailable_honest():
    rq = {"available": False, "note": "x"}
    out = render_report(RESULT, "boss", risk_quant=rq)
    assert "无法为您测算" in out
