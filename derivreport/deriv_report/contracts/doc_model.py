"""contracts/doc_model.py：Document Model（v6 · P2）。

报告内容的**唯一可变真相源**。渲染（Typst / HTML / 编辑器）都从它派生，
任何修改只改这里，不直接改 `.typ`。

关键约束：
- 数值永远以 `t="value"` 片段存在，只带 `ref`，不带数字；
- 图表交叉引用以 `t="ref"` 片段存在，编号由 `render/numbering.py` 单点计算；
- 表格块必须有 `owner_claim_id`（E14），且不能挂 WRITING_ONLY 段落。
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

BlockType = Literal["chapter", "paragraph", "table", "figure"]
SegmentType = Literal["text", "value", "ref"]
RefKind = Literal["figure", "table"]


class Mark(BaseModel):
    """行内样式（P5 编辑器划词产生）。"""

    bold: bool = False
    italic: bool = False


class Segment(BaseModel):
    """行内片段：文字 / 数值引用 / 图表交叉引用。"""

    t: SegmentType
    v: Optional[str] = None            # text
    ref: Optional[str] = None          # value: run_id / fact_id / snapshot_id / 常量名
    ns: Optional[str] = None           # value: mr / case / snap / fact / static / ctx
    field: Optional[str] = None        # value: 字段名（fact/static 为空）
    kind: Optional[RefKind] = None     # ref: figure / table
    target: Optional[str] = None       # ref: chart_id / table_id
    fmt: Literal["full", "num"] = "full"  # value 呈现：带单位 / 只出数字（表格列）
    marks: list[Mark] = Field(default_factory=list)
    # 仅用于编辑器展示的数值显示名；渲染与守卫都不使用（v9-P2）
    label: str = ""


class Column(BaseModel):
    key: str
    label: str
    align: Literal["left", "right", "center"] = "left"
    width: Optional[str] = None        # 例 "1.2fr"；缺省由发射器分配


class Row(BaseModel):
    row_id: str
    cells: dict[str, list[Segment]] = Field(default_factory=dict)


class Block(BaseModel):
    """文档块。"""

    block_id: str
    type: BlockType
    chapter_id: str
    # 段落
    claim_id: Optional[str] = None
    owner_claim_id: Optional[str] = None   # 表格必填（E14）
    role: Literal["lead", "body", "quote"] = "body"
    subsection: Optional[str] = None       # 兼容旧数据（自由文本小节名）
    section_id: Optional[str] = None       # 二级节 id，如 "S03.2"（spec 定义）
    sub_id: Optional[str] = None           # 三级小节 id，如 "S03.2.1"（按需）
    segments: list[Segment] = Field(default_factory=list)
    # 来源与状态
    origin: Literal["ai", "human", "system"] = "ai"
    writing_only: bool = False             # 用户新增段落：无锚点，禁插数值
    # 表格
    table_id: Optional[str] = None
    caption: Optional[str] = None
    number: Optional[str] = None           # 编号系统回填（"表 9-1"）
    columns: list[Column] = Field(default_factory=list)
    rows: list[Row] = Field(default_factory=list)
    # 图
    chart_id: Optional[str] = None
    src: Optional[str] = None
    figure_caption: Optional[str] = None   # 与表格 caption 区分，避免语义混用

    def is_numeric_owner(self) -> bool:
        return bool(self.owner_claim_id) and not self.writing_only


class CoverItem(BaseModel):
    """封面方案要素卡的一行（精炼版模板要求）。"""

    label: str
    segments: list[Segment] = Field(default_factory=list)


class DocModel(BaseModel):
    """整份报告的文档模型。"""

    task_id: str
    report_date: str
    report_type: str = "HEDGE_STRATEGY_EVAL"
    report_edition: str = "detailed"  # detailed（12章）/ lite（封面要素卡+8章）
    company: str = ""
    underlying: str = ""
    subtitle: str = ""  # 封面副标题（随品种与风险方向变化）
    blocks: list[Block] = Field(default_factory=list)
    cover_items: list[CoverItem] = Field(default_factory=list)  # 精炼版封面方案要素卡
    numbering: dict[str, str] = Field(default_factory=dict)  # target_id → label
    notes: list[str] = Field(default_factory=list)           # 生成期的降级/跳过说明

    # ---- 便捷查询 ----
    def chapters(self) -> list[Block]:
        return [b for b in self.blocks if b.type == "chapter"]

    def paragraphs(self, chapter_id: str | None = None) -> list[Block]:
        return [
            b
            for b in self.blocks
            if b.type == "paragraph" and (chapter_id is None or b.chapter_id == chapter_id)
        ]

    def tables(self) -> list[Block]:
        return [b for b in self.blocks if b.type == "table"]

    def figures(self) -> list[Block]:
        return [b for b in self.blocks if b.type == "figure"]

    def paragraph_value_refs(self, claim_id: str) -> list[str]:
        """仅统计**段落**中的数值引用（用户可编辑面），供 E10 账本比对。

        表格是系统生成、其引用由视图直接派生，不计入大模型写下的 anchor_refs，
        故 E10 只约束段落；完整账本用 `value_refs()`。
        """
        seen: list[str] = []
        for block in self.blocks:
            if block.type != "paragraph" or block.claim_id != claim_id:
                continue
            for seg in block.segments:
                if seg.t != "value" or not seg.ref:
                    continue
                key = seg.ref if seg.ns in ("fact", "static") else f"{seg.ref}.{seg.field or ''}".rstrip(".")
                if key and key not in seen:
                    seen.append(key)
        return seen

    def value_refs(self, claim_id: str) -> list[str]:
        """某 claim 名下所有数值引用（含其主责表格），按 ref 去重保序。

        返回形如 `CALC-001.price` / `FACT-FIN-001` 的完整引用，便于与
        `claim.anchor_refs` 直接比对（E10）。
        """
        seen: list[str] = []

        def _add(seg) -> None:
            if seg.t != "value" or not seg.ref:
                return
            key = seg.ref if seg.ns in ("fact", "static") else f"{seg.ref}.{seg.field or ''}".rstrip(".")
            if key and key not in seen:
                seen.append(key)

        for block in self.blocks:
            if block.type == "paragraph" and block.claim_id == claim_id:
                for seg in block.segments:
                    _add(seg)
            elif block.type == "table" and block.owner_claim_id == claim_id:
                for row in block.rows:
                    for segs in row.cells.values():
                        for seg in segs:
                            _add(seg)
        return seen
