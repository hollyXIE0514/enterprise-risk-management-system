"""render/numbering.py：章 / 图 / 表编号与交叉引用的单点计算（ADR-10）。

为什么必须单点：编号一旦由 Typst 与 HTML 各算一套，删图或插表后两边必然漂移。
因此 Typst 侧 `#set figure(numbering: none)`，caption 里直接用本模块算好的字符串。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..contracts.doc_model import Block
from ..report_spec import CHAPTER_TITLES, CHAPTER_SEQ  # noqa: F401  （下游可能复用）

_KIND_LABEL = {"figure": "图", "table": "表"}


@dataclass
class Numbering:
    """target_id → 显示标签（"图 2-1" / "表 9-1"）。"""

    labels: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def label(self, kind: str, target: str) -> str | None:
        return self.labels.get(f"{kind}:{target}")

    def resolve(self, kind: str, target: str) -> str:
        found = self.label(kind, target)
        if found is None:
            raise KeyError(f"交叉引用目标不存在: {kind}:{target}")
        return found

    def as_dict(self) -> dict[str, str]:
        return dict(self.labels)


def assign_numbers(blocks: list[Block]) -> Numbering:
    """按文档顺序重排图/表编号，并回填到 block.number。

    规则：`图 {章号}-{章内序号}`、`表 {章号}-{章内序号}`。
    删除块后再跑一次即可自动重排，编号不留空号。
    """
    numbering = Numbering()
    counters: dict[tuple[str, str], int] = {}

    for block in blocks:
        kind: str | None = None
        target: str | None = None

        if block.type == "figure" and block.chart_id:
            kind, target = "figure", block.chart_id
        elif block.type == "table" and block.table_id:
            kind, target = "table", block.table_id
        if not kind or not target:
            continue

        chapter_no = CHAPTER_SEQ.get(block.chapter_id)
        if chapter_no is None:
            numbering.notes.append(f"{kind}:{target} 所属章节未知（{block.chapter_id}），跳过编号")
            continue

        key = (block.chapter_id, kind)
        counters[key] = counters.get(key, 0) + 1
        label = f"{_KIND_LABEL[kind]} {chapter_no}-{counters[key]}"

        block.number = label
        numbering.labels[f"{kind}:{target}"] = label

    return numbering


def resolve_reference_numbers(blocks: list[Block], numbering: Numbering) -> list[str]:
    """校验所有 ref 片段的目标存在；返回缺失清单（供守卫 E11 使用）。"""
    missing: list[str] = []
    for block in blocks:
        segments = list(block.segments)
        for row in block.rows:
            for cell in row.cells.values():
                segments.extend(cell)
        for seg in segments:
            if seg.t == "ref" and seg.kind and seg.target:
                if numbering.label(seg.kind, seg.target) is None:
                    missing.append(f"{seg.kind}:{seg.target}")
    return missing
