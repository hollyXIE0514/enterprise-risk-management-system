"""语言质量评分：长度 / 因果 / 空泛词 / 重复度（P7-4）。"""

from __future__ import annotations

from deriv_report.quality.prose import (
    CAUSAL_WORDS,
    MIN_CHARS,
    overlap_ratio,
    prose_violations,
    score_claim,
)

GOOD = (
    "当碳酸锂价格上行时，采购成本在下一个定价周期才完整反映，因此毛利被压缩的幅度"
    "取决于长协占比与调价频率。若价格在季度内快速上行，未覆盖部分直接进入成本，"
    "现金流缺口出现在采购付款与销售回款的时间差上。这一传导链条的边界在于基差稳定，"
    "一旦基差走阔，期权赔付与实际采购支出的补偿关系会出现缺口。"
)


def test_good_paragraph_scores_clean():
    result = score_claim(GOOD)
    assert result["issues"] == []
    assert result["score"] == 100


def test_too_short_flagged():
    result = score_claim("价格风险值得关注。")
    assert any("过短" in issue for issue in result["issues"])


def test_banned_words_flagged():
    body = GOOD + "该方案显著提升整体有效性。"
    result = score_claim(body)
    assert any("空泛词" in issue for issue in result["issues"])


def test_missing_causal_flagged():
    body = "本方案覆盖采购敞口。" * 10  # 长但无因果/条件
    result = score_claim(body)
    assert any("因果" in issue for issue in result["issues"])


def test_duplicate_detection():
    assert overlap_ratio(GOOD, GOOD) == 1.0
    other = "汇率通过进口成本传导，若人民币贬值，采购成本上行，因此毛利承压。" * 3
    result = score_claim(GOOD, peers=[other])
    assert result["issues"] == []


def test_near_duplicate_flagged():
    result = score_claim(GOOD, peers=[GOOD])
    assert any("重复度" in issue for issue in result["issues"])


def test_prose_violations_groups_by_section():
    claims = [
        {"claim_id": "A", "section_id": "S01", "claim_text": "太短。"},
        {"claim_id": "B", "section_id": "S01", "claim_text": GOOD},
        {"claim_id": "C", "section_id": "S02", "claim_text": GOOD},
    ]
    violations = prose_violations(claims)
    assert len(violations) == 1
    assert violations[0].startswith("A:")


def test_causal_word_list_nonempty():
    assert CAUSAL_WORDS and MIN_CHARS > 0
