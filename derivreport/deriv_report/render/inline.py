"""render/inline.py：行内文本与占位符的唯一解析入口。

上游 claims 里的 `{{ns:ref}}` 在此被拆成**片段**（text / value / ref），
下游（Typst 发射器、HTML、编辑器）都消费片段，不再各自正则。

三条纪律：
1. 文本片段必须转义 Typst 标记字符；
2. value 片段只带 ref，不带数字；
3. 解析失败（路径不合法）直接抛错，不静默跳过。
"""

from __future__ import annotations

import re

PLACEHOLDER_RE = re.compile(r"\{\{\s*(mr|case|snap|fact|static|ctx)\s*[:：.]\s*([^}]+?)\s*\}\}")

#: Typst 标记中有语义、正文必须转义的字符
ESCAPE_CHARS = set("\\#$*_@<>[]~{}")

NAMESPACES = ("mr", "case", "snap", "fact", "static", "ctx")


def escape_typst(text: str) -> str:
    """把正文当纯文本处理，转义 Typst 标记字符。"""
    if not text:
        return ""
    return "".join("\\" + ch if ch in ESCAPE_CHARS else ch for ch in text)


def escape_string(text: str) -> str:
    """转义 Typst 字符串字面量（用于 report.with(...) 参数）。"""
    return (text or "").replace("\\", "\\\\").replace('"', '\\"')


def split_ref(ref: str) -> tuple[str, str]:
    """`CALC-001.price` → ("CALC-001", "price")；无字段时字段为空串。"""
    head, _, tail = ref.partition(".")
    return head.strip(), tail.strip()


def parse_segments(text: str) -> list[dict]:
    """claims 文本 → 片段列表。

    返回 `[{"t": "text", "v": "..."}, {"t": "value", "ref": "CALC-001.price"}, ...]`
    """
    segments: list[dict] = []
    last = 0
    for match in PLACEHOLDER_RE.finditer(text or ""):
        if match.start() > last:
            segments.append({"t": "text", "v": text[last : match.start()]})
        ns, ref = match.group(1), match.group(2)
        head, field = split_ref(ref)
        if ns in ("fact", "static"):
            segments.append({"t": "value", "ref": head, "ns": ns})
        elif ns == "case":
            segments.append({"t": "value", "ref": head, "ns": ns, "field": field or "event_name"})
        else:
            segments.append({"t": "value", "ref": head, "ns": ns, "field": field})
        last = match.end()
    if last < len(text or ""):
        segments.append({"t": "text", "v": text[last:]})
    return segments


def segments_plain_text(segments: list[dict]) -> str:
    """片段 → 占位符文本（回写 claims / 落库时用，保证可逆）。"""
    out: list[str] = []
    for seg in segments:
        if seg["t"] == "text":
            out.append(seg.get("v", ""))
        elif seg["t"] == "ref":
            out.append(seg.get("label", ""))
        else:
            ns = seg.get("ns", "mr")
            if ns in ("fact", "static"):
                out.append("{{" + ns + ":" + seg["ref"] + "}}")
            else:
                out.append("{{" + ns + ":" + seg["ref"] + "." + seg.get("field", "") + "}}")
    return "".join(out)


def segment_marks(seg) -> tuple[bool, bool]:
    """片段的行内样式：返回 (bold, italic)。

    Mark 模型是「一个对象带两个布尔」，但历史数据里也可能出现
    [{bold:true},{italic:true}] 两个对象，这里统一聚合成布尔。
    """
    bold = False
    italic = False
    for mark in getattr(seg, "marks", None) or []:
        bold = bold or bool(getattr(mark, "bold", False))
        italic = italic or bool(getattr(mark, "italic", False))
    return bold, italic
