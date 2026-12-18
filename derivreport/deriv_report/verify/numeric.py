"""verify/numeric.py：数值精确核验（LLM 零数值接触 + 无锚数字）。"""

from __future__ import annotations

import re

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")

# 去掉占位符（标准 + 松散两种）
_STRIP = re.compile(r"\{\{[^}]+\}\}|\{[a-z]+\.[^}]+\}")

# 年份（1900-2099）不算漏写数值
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")

# 对象 ID（CALC-001 / SCN-001 / CASE-A01 / FACT-FIN-001 / EV-001 ...）不算漏写数值
_ID = re.compile(r"\b[A-Z]+(?:-[A-Z0-9]+)+\b")


def find_raw_numbers(text: str) -> list[str]:
    """去掉占位符/年份/对象ID后残留的裸数字 = LLM 漏写数值。

    只报「金额/百分比」类：有小数点，或 ≥4 位整数；短数字（001/01/48）
    视为编号或计数，不算漏写。
    """
    stripped = _STRIP.sub("", text)
    stripped = _YEAR.sub("", stripped)
    stripped = _ID.sub("", stripped)
    result = []
    for m in _NUMBER.finditer(stripped):
        s = m.group()
        if "." in s or "," in s:
            result.append(s)
        elif len(s.replace(",", "")) >= 4:
            result.append(s)
    return result
