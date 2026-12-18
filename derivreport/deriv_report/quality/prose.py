"""quality/prose.py：LLM 论证语言的确定性评分（不依赖模型）。

评分只看可机检的特征：长度、因果/条件表达、空泛词、与同章其他主张的重复度。
不达标的主张会被"定向重写"，评分结果只进核查空间，不出现在报告里。
"""

from __future__ import annotations

import re
from typing import Iterable

#: 空泛词（机检用；与 writing.DE_AI_RULES 的第 6 条保持同源）
BANNED_WORDS = (
    "进行", "开展", "实现", "提升", "优化", "加强", "完善", "推动", "促进",
    "构建", "打造", "形成", "赋能", "助力", "落地", "打通", "对齐", "拉齐",
    "抓手", "载体", "体系", "生态", "矩阵", "链路", "维度", "层面", "视角",
    "逻辑", "颗粒度", "痛点", "场景", "组合拳", "护城河", "闭环",
    "值得注意", "需要强调", "换言之", "由此可见", "综上所述",
    "显著", "大幅", "充分", "有效",
)

#: 因果/条件连接词（至少命中一个，说明有论证结构而不是罗列结论）
CAUSAL_WORDS = (
    "因", "导致", "若", "除非", "意味着", "取决于", "使得", "因此", "从而",
    "当", "一旦", "否则", "边界", "条件下",
)

MIN_CHARS = 80
MAX_CHARS = 380
#: 导语（role=lead）是结构过渡，长度要求更宽松
LEAD_MIN_CHARS = 40
LEAD_MAX_CHARS = 280
MAX_TRIGRAM_OVERLAP = 0.6

_PUNCT = re.compile(r"[\s，。；：、！？,.;:!?（）()《》\"“”‘’\-—…]+")


def _normalize(text: str) -> str:
    return _PUNCT.sub("", text or "")


def _trigrams(text: str) -> set[str]:
    body = _normalize(text)
    return {body[i : i + 3] for i in range(len(body) - 2)} if len(body) >= 3 else set()


def overlap_ratio(a: str, b: str) -> float:
    """两条文本的 3-gram 重合度（以较小集合为分母）。"""
    ta, tb = _trigrams(a), _trigrams(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def score_claim(text: str, *, peers: Iterable[str] = (), role: str = "body") -> dict:
    """返回 {score, issues}；issues 为空表示达标。"""
    issues: list[str] = []
    body = text or ""
    length = len(body)

    min_chars = LEAD_MIN_CHARS if role == "lead" else MIN_CHARS
    max_chars = LEAD_MAX_CHARS if role == "lead" else MAX_CHARS

    if length < min_chars:
        issues.append(f"过短（{length} 字）")
    elif length > max_chars:
        issues.append(f"过长（{length} 字）")

    if not any(word in body for word in CAUSAL_WORDS):
        issues.append("缺少因果或条件表达")

    banned = [word for word in BANNED_WORDS if word in body]
    if banned:
        issues.append("空泛词：" + "、".join(banned[:3]))

    for peer in peers:
        if peer and overlap_ratio(body, peer) > MAX_TRIGRAM_OVERLAP:
            issues.append("与同章其他主张重复度过高")
            break

    score = max(0, 100 - 20 * len(issues))
    return {"score": score, "issues": issues, "length": length}


def needs_rewrite(text: str, *, peers: Iterable[str] = ()) -> bool:
    return bool(score_claim(text, peers=peers)["issues"])


def prose_violations(claims: list[dict]) -> list[str]:
    """对一批主张做机检，返回可读的违规清单（供重写 prompt 使用）。"""
    violations: list[str] = []
    by_section: dict[str, list[dict]] = {}
    for claim in claims:
        by_section.setdefault(claim.get("section_id", ""), []).append(claim)

    for section_claims in by_section.values():
        texts = [c.get("claim_text", "") for c in section_claims]
        for index, claim in enumerate(section_claims):
            text = texts[index]
            peers = [t for j, t in enumerate(texts) if j != index]
            result = score_claim(text, peers=peers, role=claim.get("role", "body"))
            if result["issues"]:
                violations.append(
                    f"{claim.get('claim_id')}: {'；'.join(result['issues'])}"
                )
    return violations
