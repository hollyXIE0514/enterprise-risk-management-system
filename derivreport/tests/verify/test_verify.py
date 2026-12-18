"""四层核验测试：LLM 漏数值 + 免责声明模板。"""

from deriv_report.verify.disclosure import check_disclaimer
from deriv_report.verify.numeric import find_raw_numbers


def test_find_raw_numbers():
    assert find_raw_numbers("覆盖率 {{mr:CHK-002.coverage_ratio}} 未覆盖 {{mr:CHK-002.uncovered_quantity}}") == []
    assert find_raw_numbers("价格是 2280.19 元") == ["2280.19"]  # LLM 漏写
    assert find_raw_numbers("{mr.CALC-001.price} 元") == []  # 松散占位符也算占位符
    assert find_raw_numbers("2022 年锂价暴涨") == []  # 年份不算漏写
    assert find_raw_numbers("情景 SCN-001 的终端价格 {mr.SCN-001.terminal_price}") == []  # ID 不算漏写
    assert find_raw_numbers("情景 001 和 002") == []  # 短编号不算漏写
    assert find_raw_numbers("成本 10000 元") == ["10000"]  # ≥4 位整数算漏写


def test_check_disclaimer():
    assert check_disclaimer("本报告结论仅为风险管理评估，不构成任何投资或交易建议。") is True
    assert check_disclaimer("仅供参考") is False
