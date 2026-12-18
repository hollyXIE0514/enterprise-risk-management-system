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
}


def test_analyst_keeps_codes_and_verdicts():
    out = render_report(RESULT, "analyst")
    assert "INPUT_COST" in out
    assert "反面教材" in out
    assert "C1=0.004" in out
    assert "缺口" in out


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
