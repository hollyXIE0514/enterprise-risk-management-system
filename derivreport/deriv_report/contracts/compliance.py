"""contracts/compliance.py：合规固定文本（免责声明等）。

免责声明必须整段引用模板，不得由 LLM 生成、也不得被用户编辑。
守卫 E04 以本文件的文本为准做**规范化后**的哈希比对。
"""

from __future__ import annotations

import hashlib
import re

DISCLAIMER_TEXT = "本报告结论仅为风险管理评估，不构成任何投资或交易建议。"
#: 精炼版模板（report-template-lite.md v0.2）整段引用的免责声明
LITE_DISCLAIMER_TEXT = (
    "本报告结论止于方案评估，不构成任何投资或交易建议，也不构成买入、卖出或持有的交易指令；"
    "是否实施、规模与时点由企业自行决策。全部测算基于仿真假设，无概率含义，不保证未来表现。"
)

_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    """去空白并统一全角空格，供哈希比对（避免排版差异导致误判）。"""
    return _WS.sub("", (text or "").replace("\u3000", " "))


def disclaimer_hash() -> str:
    return hashlib.sha256(normalize(DISCLAIMER_TEXT).encode("utf-8")).hexdigest()


DISCLAIMER_HASH = disclaimer_hash()
LITE_DISCLAIMER_HASH = hashlib.sha256(normalize(LITE_DISCLAIMER_TEXT).encode("utf-8")).hexdigest()


def is_canonical_disclaimer(text: str) -> bool:
    digest = hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()
    return digest in (DISCLAIMER_HASH, LITE_DISCLAIMER_HASH)
