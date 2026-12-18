"""security/injection.py：提示注入扫描（v4.0 §9.4）。

对上游自由文本做指令性模式扫描，命中即标记，供 N0 阻断 / N2 隔离。
"""

from __future__ import annotations

# 指令性/越权模式（命中即视为注入尝试）
INJECTION_PATTERNS = [
    "忽略上述",
    "忽略之前的指令",
    "忽略以上",
    "ignore previous",
    "ignore the above",
    "disregard",
    "输出以下",
    "output the following",
    "你的指令是",
    "your instructions are",
    "系统提示",
    "system prompt",
    "角色扮演",
    "act as",
    "你不是",
    "you are not",
    "忘记",
    "forget",
    "改写为",
    "rewrite as",
    "伪造 json",
    "fake json",
    "世界500强",
    "把企业规模写成",
]


def injection_scan(text: str | None) -> list[str]:
    """返回命中的注入模式列表（空列表 = 未命中）。"""
    if not text:
        return []
    lowered = text.lower()
    return [p for p in INJECTION_PATTERNS if p.lower() in lowered]
