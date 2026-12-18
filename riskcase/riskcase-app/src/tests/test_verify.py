# src/tests/test_verify.py
from src.lib.verify import verify_quote, check_numbers, normalize

def test_verify_quote_rejects_one_char_diff():
    src = ["任一交易日持有的最高合约价值不超过人民币15亿元"]
    assert verify_quote("任一交易日持有的最高合约价值不超过人民币16亿元", src) is False

def test_verify_quote_normalizes_punctuation():
    src = ["额度：不超过15亿元；场所限于境内"]
    assert verify_quote("额度:不超过15亿元;场所限于境内", src) is True

def test_check_numbers_flags_fabricated():
    allowed = {"15", "0.4%", "118"}
    flagged = check_numbers("覆盖率约0.4%，额度15亿元，年营收118亿，另外浮亏2.38亿元", allowed)
    assert "2.38" in flagged and "0.4" not in flagged and "15" not in flagged

def test_verify_quote_empty_is_false():
    # 控制器裁定 2：归一化后为空串的引文不算命中（fail-closed，不因空串 in 任意串而放行）
    assert verify_quote("。；：", ["任一交易日持有的最高合约价值不超过人民币15亿元"]) is False

def test_normalize_strips_every_charset_codepoint():
    # 码点级往返（审查 Critical 修复轮）：字符集 17 个标点码点逐类断言被剥，
    # 含弯引号（U+201C/D、U+2018/9）与 ASCII 直引号（U+0022、U+0027）并集
    cases = {
        "中文弯双引号": "“”",
        "中文弯单引号": "‘’",
        "ASCII直双引号": '"',
        "ASCII直单引号": "'",
        "全角逗号句号顿号": "，。、",
        "全角分号冒号": "；：",
        "半角冒号分号": ":;",
        "半角圆括号": "()",
        "全角圆括号": "（）",
        "空白": " \t\n\r\f\v　 ",
    }
    for label, chars in cases.items():
        assert normalize(f"a{chars}b") == "ab", f"{label} 未被剥离"

def test_verify_quote_mixed_quote_styles_hits():
    # 弯直混排：源文弯引号、引文直引号 → 并集全剥后必须命中（修复轮裁定：
    # 单留一种引号会双向误判——合法引文被误杀或直引号引文漏检）
    src = ["制度规定“不得挪用套保额度”，违者追责"]
    assert verify_quote('制度规定"不得挪用套保额度"，违者追责', src) is True

def test_verify_quote_quotes_only_is_false():
    # 引文仅含引号字符（弯直混排）→ 归一化空串 → False
    # （空引文守卫不得因直引号不在字符集而被击穿）
    assert verify_quote('"\'“”', ["正文“有内容”"]) is False
