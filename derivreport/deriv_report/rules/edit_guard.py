"""rules/edit_guard.py：编辑守卫 E01–E14（P4）。

守卫只读**文档模型 + 数据表 + claims**，不碰 Redis/Mongo，可在节点里直接调用，
也可在 API 层做"保存前预检"。

分级：
- BLOCKING：必须修，否则不允许进入排版/发布；
- RETRYABLE：允许继续，但要进审计（如悬空引用在草稿期只标红，发布期转 BLOCKING）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, Optional

from ..contracts.compliance import is_canonical_disclaimer
from ..contracts.doc_model import Block, DocModel, Segment
from ..contracts.result import CHAPTER_TITLES
from ..report_spec import chapter_titles_for, normalize_edition

Level = Literal["BLOCKING", "RETRYABLE"]

# 允许出现在正文里的"非数值"形态：对象 ID（CALC-001 / S07）、年份
_ID_RE = re.compile(r"[A-Za-z]{1,4}[-_]?\d+[A-Za-z0-9-]*")
_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
# 日期不是"数据字面量"：ISO / 中文日期整体跳过，避免 2026-08-12 被拆成 08、12
_DATE_RE = re.compile(
    r"(?<!\d)(?:19|20)\d{2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{1,2}(?!\d)"
    r"|(?<!\d)(?:19|20)\d{2}\s*年\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?"
    r"|(?<!\d)\d{1,2}\s*月\s*\d{1,2}\s*日"
)
# 候选"数据型数字"：带千分位/小数/百分号的整体，或纯数字串
_DATA_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*%?")
# 被"文本化"的交叉引用：图 2-1 / 表 9-1 / 图2-1
_XREF_TEXT_RE = re.compile(r"[图表]\s*\d+\s*[-–]\s*\d+")


@dataclass
class Finding:
    rule: str
    level: Level
    message: str
    block_id: Optional[str] = None
    claim_id: Optional[str] = None
    hint: str = ""

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "level": self.level,
            "message": self.message,
            "block_id": self.block_id,
            "claim_id": self.claim_id,
            "hint": self.hint,
        }


@dataclass
class GuardReport:
    findings: list[Finding] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not any(f.level == "BLOCKING" for f in self.findings)

    def add(self, rule: str, level: Level, message: str, **kwargs) -> None:
        self.findings.append(Finding(rule=rule, level=level, message=message, **kwargs))

    def by_rule(self, rule: str) -> list[Finding]:
        return [f for f in self.findings if f.rule == rule]

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "stats": self.stats,
            "findings": [f.to_dict() for f in self.findings],
            "blocking": sum(1 for f in self.findings if f.level == "BLOCKING"),
            "retryable": sum(1 for f in self.findings if f.level == "RETRYABLE"),
        }


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


def find_literal_numbers(text: str) -> list[str]:
    """正文中"像数据"的裸数字。

    判定口径（避免误杀中文行文里的数量词）：
    - 一位整数（0–9）视为数量词，放行（如"1 个百分点""接近 1 时"）；
    - 两位及以上整数、带小数、带百分号的，一律视为数据，必须用占位符。
    """
    stripped = _ID_RE.sub("", text or "")
    stripped = _DATE_RE.sub("", stripped)
    stripped = _YEAR_RE.sub("", stripped)
    hits: list[str] = []
    for match in _DATA_NUM_RE.finditer(stripped):
        token = match.group()
        digits = token.replace(",", "").replace("%", "").replace(".", "")
        if "." in token or "%" in token or len(digits) >= 2:
            hits.append(token)
    return hits


def _iter_segments(block: Block):
    for seg in block.segments:
        yield seg
    for row in block.rows:
        for segs in row.cells.values():
            for seg in segs:
                yield seg


def _resolve_value(data: dict | None, seg: Segment) -> object:
    """与 edit_view 同一套解析规则；返回 None 表示未命中。"""
    if not data or not seg.ref:
        return None
    ns = seg.ns or "mr"
    if ns == "mr":
        return (data.get("model", {}).get(seg.ref) or {}).get(seg.field or "")
    if ns == "case":
        return (data.get("case", {}).get(seg.ref) or {}).get(seg.field or "event_name")
    if ns == "snap":
        return (data.get("snap", {}).get(seg.ref) or {}).get(seg.field or "")
    if ns == "fact":
        return data.get("facts", {}).get(seg.ref)
    if ns == "static":
        return data.get("static", {}).get(seg.ref)
    if ns == "ctx":
        return (data.get("ctx", {}).get(seg.ref) or {}).get(seg.field or "title")
    return None


_REF_WRAP_RE = re.compile(r"^\{\{?\s*([A-Za-z]+)\s*[:：.]\s*(.+?)\s*\}?\}$")


def _normalize_ref(ref: str) -> str:
    """统一锚点写法：`{{mr:CALC-001.price}}` 与 `mr:CALC-001.price` 与 `CALC-001.price` 等价。

    LLM 写下的 anchor_refs 常带占位符外壳，不能因此误判为"未登记锚点"。
    """
    text = (ref or "").strip()
    wrapped = _REF_WRAP_RE.match(text)
    if wrapped:
        body = wrapped.group(2)
    elif ":" in text or "：" in text:
        body = text.replace("：", ":").split(":", 1)[1]
    else:
        body = text
    return body.replace(":", ".").strip().rstrip(".")


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def diff_findings(baseline: GuardReport, current: GuardReport) -> GuardReport:
    """只保留"本次编辑新引入"的问题。

    报告里可能本来就存在历史问题（LLM 早期写下的行文、上游数据的既有缺口），
    一次无关的编辑不该因此被全篇拒绝；只对新增违规负责。
    """
    seen = {(f.rule, f.block_id or "", f.claim_id or "", f.message) for f in baseline.findings}
    remaining = [
        f
        for f in current.findings
        if (f.rule, f.block_id or "", f.claim_id or "", f.message) not in seen
    ]
    stats = dict(current.stats)
    stats["preexisting"] = len(current.findings) - len(remaining)
    return GuardReport(findings=remaining, stats=stats)


def check_document(
    doc: DocModel,
    claims: list[dict] | None = None,
    data: dict | None = None,
    *,
    publish: bool = False,
) -> GuardReport:
    """对文档模型跑全套守卫。

    `publish=True` 时把"悬空引用"从 RETRYABLE 升级为 BLOCKING（发布前必须清零）。
    """
    report = GuardReport()
    paragraphs = [b for b in doc.blocks if b.type == "paragraph"]

    report.stats = {
        "blocks": len(doc.blocks),
        "paragraphs": len(paragraphs),
        "tables": len(doc.tables()),
        "figures": len(doc.figures()),
        "publish": publish,
    }

    # ---- E01 正文无裸数字 -------------------------------------------------
    for block in doc.blocks:
        if block.type not in ("paragraph", "table"):
            continue
        for seg in _iter_segments(block):
            if seg.t != "text":
                continue
            hits = find_literal_numbers(seg.v or "")
            if hits:
                report.add(
                    "E01",
                    "BLOCKING",
                    f"正文出现数值字面量 {hits}",
                    block_id=block.block_id,
                    claim_id=block.claim_id,
                    hint="数值必须用占位符引用上游数据，不能手写",
                )

    # ---- E02 数值引用可解析 ------------------------------------------------
    for block in doc.blocks:
        for seg in _iter_segments(block):
            if seg.t != "value":
                continue
            if data is not None and _resolve_value(data, seg) is None:
                report.add(
                    "E02",
                    "BLOCKING",
                    f"数值引用无法解析：{seg.ns}:{seg.ref}.{seg.field or ''}",
                    block_id=block.block_id,
                    claim_id=block.claim_id or block.owner_claim_id,
                )

    # ---- E03 章节骨架（按报告版本校验：详细版 12 章 / 精炼版 8 章）----------
    expected_titles = chapter_titles_for(normalize_edition(getattr(doc, "report_edition", "detailed")))
    chapter_ids = [b.chapter_id for b in doc.blocks if b.type == "chapter"]
    if chapter_ids != list(expected_titles):
        report.add(
            "E03",
            "BLOCKING",
            f"章节骨架不完整或顺序不符：{chapter_ids}",
            hint=f"{len(expected_titles)} 章必须齐全且按 S01–S{len(expected_titles):02d} 顺序排列",
        )

    # ---- E04 免责声明 ------------------------------------------------------
    if claims is not None:
        disclaimer_claims = [c for c in claims if c.get("claim_type") == "DISCLAIMER"]
        if not disclaimer_claims:
            report.add("E04", "BLOCKING", "缺少免责声明主张", hint="免责声明必须整段引用模板")
        for claim in disclaimer_claims:
            blocks = [b for b in paragraphs if b.claim_id == claim.get("claim_id")]
            if not blocks:
                report.add(
                    "E04", "BLOCKING", "免责声明段落被删除", claim_id=claim.get("claim_id")
                )
                continue
            text = "".join(seg.v or "" for seg in blocks[0].segments if seg.t == "text")
            if not is_canonical_disclaimer(text):
                report.add(
                    "E04",
                    "BLOCKING",
                    "免责声明被改写（与模板哈希不一致）",
                    block_id=blocks[0].block_id,
                    claim_id=claim.get("claim_id"),
                )

    # ---- E05 图表编号（双向配对的前置）-------------------------------------
    for block in doc.tables() + doc.figures():
        if not block.number:
            report.add(
                "E05",
                "RETRYABLE",
                f"{block.type} 缺少编号",
                block_id=block.block_id,
                hint="重新编号后应恢复",
            )

    # ---- E06 BLOCKING 主张未被删空 -----------------------------------------
    if claims is not None:
        for claim in claims:
            if claim.get("criticality") != "BLOCKING":
                continue
            claim_id = claim.get("claim_id")
            has_para = any(b.claim_id == claim_id for b in paragraphs)
            has_table = any(b.owner_claim_id == claim_id for b in doc.tables())
            if not has_para and not has_table:
                report.add(
                    "E06",
                    "BLOCKING",
                    "BLOCKING 主张被整段删除",
                    claim_id=claim_id,
                    hint="如需删除，请先驳回重生成或修改主张分级",
                )

    # ---- E10 锚点账本（只约束用户可编辑的段落）-----------------------------
    if claims is not None:
        for claim in claims:
            claim_id = claim.get("claim_id")
            anchors = {_normalize_ref(a) for a in (claim.get("anchor_refs") or [])}
            used = {_normalize_ref(r) for r in doc.paragraph_value_refs(claim_id)}
            missing = sorted(used - anchors)
            if missing:
                report.add(
                    "E10",
                    "BLOCKING",
                    f"正文引用了未登记锚点：{missing}",
                    claim_id=claim_id,
                    hint="anchor_refs 必须覆盖正文中的全部数值引用",
                )

    # ---- E11 悬空引用 / E13 引用被文本化 ------------------------------------
    for block in doc.blocks:
        for seg in _iter_segments(block):
            if seg.t == "ref" and seg.kind and seg.target:
                if seg.kind not in ("figure", "table") or not doc.numbering.get(f"{seg.kind}:{seg.target}"):
                    level: Level = "BLOCKING" if publish else "RETRYABLE"
                    report.add(
                        "E11",
                        level,
                        f"交叉引用悬空：{seg.kind}:{seg.target}",
                        block_id=block.block_id,
                        hint="目标图表可能已被删除，请移除该引用",
                    )
            if seg.t == "text" and _XREF_TEXT_RE.search(seg.v or ""):
                report.add(
                    "E13",
                    "BLOCKING",
                    "交叉引用被写成文字（可被改成任意编号）",
                    block_id=block.block_id,
                    hint="请通过引用插入器插入图表引用",
                )

    # ---- E14 表格归属 ------------------------------------------------------
    for table in doc.tables():
        if not table.owner_claim_id:
            report.add(
                "E14",
                "BLOCKING",
                "表格未绑定主责 claim",
                block_id=table.block_id,
                hint="每张表必须归属一个非 WRITING_ONLY 的 claim",
            )
        elif table.writing_only:
            report.add(
                "E14",
                "BLOCKING",
                "表格不能挂在 WRITING_ONLY 段落上",
                block_id=table.block_id,
            )

    return report
