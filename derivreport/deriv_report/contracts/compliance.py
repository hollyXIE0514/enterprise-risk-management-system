"""contracts/compliance.py：合规固定文本（免责声明等）。

免责声明必须整段引用模板，不得由 LLM 生成、也不得被用户编辑。
守卫 E04 以本文件的文本为准做**规范化后**的哈希比对。
"""

from __future__ import annotations

import hashlib
import re

DISCLAIMER_TEXT = "本报告结论仅为风险管理评估，不构成任何投资或交易建议。"

_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    """去空白并统一全角空格，供哈希比对（避免排版差异导致误判）。"""
    return _WS.sub("", (text or "").replace("\u3000", " "))


def disclaimer_hash() -> str:
    return hashlib.sha256(normalize(DISCLAIMER_TEXT).encode("utf-8")).hexdigest()


DISCLAIMER_HASH = disclaimer_hash()


def is_canonical_disclaimer(text: str) -> bool:
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest() == DISCLAIMER_HASH
