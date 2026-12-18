"""publish/versioning.py：报告版本号规则（v8-B）。

- 首次发布：1.0.0；
- 内容变化（文字/数据/主张）：minor +1（1.0.0 → 1.1.0）；
- 结构变化（章节数/顺序/块结构改变）：major +1（1.1.0 → 2.0.0）。
"""

from __future__ import annotations

import hashlib
import json
import re

_SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def parse_version(value: str) -> tuple[int, int, int]:
    match = _SEMVER.match((value or "").strip())
    if not match:
        return (1, 0, 0)
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def format_version(parts: tuple[int, int, int]) -> str:
    return f"{parts[0]}.{parts[1]}.{parts[2]}"


def next_version(
    existing: list[str],
    *,
    structure_changed: bool = False,
    content_changed: bool = True,
) -> str:
    """根据历史版本计算下一版版本号。"""
    if not existing:
        return "1.0.0"
    major, minor, patch = max((parse_version(v) for v in existing), default=(1, 0, 0))
    if structure_changed:
        return format_version((major + 1, 0, 0))
    if content_changed:
        return format_version((major, minor + 1, 0))
    return format_version((major, minor, patch))


def structure_signature(doc_dict: dict) -> str:
    """结构指纹：章节顺序 + 每章块数（判断"结构是否变化"）。"""
    blocks = doc_dict.get("blocks") or []
    chapters: list[tuple[str, int]] = []
    for block in blocks:
        chapter_id = block.get("chapter_id") or ""
        if block.get("type") == "chapter":
            chapters.append((chapter_id, 0))
        elif chapters:
            chapters[-1] = (chapters[-1][0], chapters[-1][1] + 1)
    body = json.dumps({"chapters": chapters}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def content_signature(doc_dict: dict, data: dict) -> str:
    """内容指纹：Document Model + 数据表（幂等键）。"""
    body = json.dumps(
        {"doc": doc_dict, "data": data}, ensure_ascii=False, sort_keys=True
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()
