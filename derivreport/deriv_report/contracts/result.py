"""DerivReport 结果契约（DerivReportResultV1，provisional v0.1）。

定义报告最终产物 + 审核所依赖的结构化结果。
章节固定 **12 项**（S01–S12，由 `report_spec.py` 单点定义）；
原 S13「审计附录」已移除——核查属于「核查空间」，不进报告。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Optional

from pydantic import BaseModel, Field

from ..report_spec import CHAPTER_TITLES as _SPEC_TITLES
from .logical import AnchorType, ChapterStatus, GapCode, Outcome

# 固定 12 章：从 report_spec 派生（改章节只改 spec）
CHAPTER_TITLES: dict[str, str] = dict(_SPEC_TITLES)


class GapDetail(BaseModel):
    """gap_detail 结构化（v4.0 §2.6 提案 E）。"""

    gap_code: GapCode
    check_id: str
    expected: Optional[str] = None
    actual: Optional[str] = None
    affected_sections: list[str] = Field(default_factory=list)
    owner: str  # RiskCase / Derivative / DerivReport / 外部许可
    required_action: str


class Chapter(BaseModel):
    """章节结果（固定 12 项，S01–S12）。"""

    chapter_id: str  # S01..S12
    title: str
    status: ChapterStatus
    # GAP 章三要素（status=GAP 时必填，v4.0 §8.6）
    gap_code: Optional[GapCode] = None
    affected_sections: list[str] = Field(default_factory=list)
    owner: Optional[str] = None


class ClaimMapping(BaseModel):
    """主张→锚点映射（v4.0 §8.4，anchor_type 与六命名空间一一对应）。"""

    claim_id: str
    section_id: str
    anchor_type: AnchorType
    refs: list[str] = Field(default_factory=list)


class RemovedClaim(BaseModel):
    """被移除主张（透明披露，v4.0 §5.4）。"""

    claim_id: str
    text: str
    reason: str


class Versions(BaseModel):
    """版本六元组（code / prompt / model / contract / rules / template / typst）。"""

    code: str
    prompt: str
    model: str
    contract: str
    rules: Optional[str] = None
    template: Optional[str] = None
    typst: Optional[str] = None

    def six_tuple(self) -> dict[str, str]:
        """签批页展示用：只保留有值的项。"""
        items = {
            "code": self.code,
            "prompt": self.prompt,
            "model": self.model,
            "contract": self.contract,
            "rules": self.rules or "",
            "template": self.template or "",
            "typst": self.typst or "",
        }
        return {k: v for k, v in items.items() if v}


class BranchStatus(BaseModel):
    """风险路径分支状态（V33：open_quantity 缺失/假设 → UNKNOWN）。"""

    path_id: str
    status: str  # QUANTIFIED / QUALITATIVE / UNKNOWN


class ReviewRecord(BaseModel):
    """审核记录（v4.0 §10.2）。"""

    reviewer: str
    reviewed_at: datetime
    decision: str  # APPROVE / REJECT
    note: Optional[str] = None
    spotcheck_claims: list[str] = Field(default_factory=list)


class DerivReportResultV1(BaseModel):
    """报告最终结果（N6 组装，N7 前须 APPROVED）。"""

    report_id: str
    report_bundle_id: str
    task_id: str
    case_bundle_id: str
    derivative_bundle_id: str
    report_type: str
    report_version: str = "1.0.0"

    outcome: Outcome
    gap_details: list[GapDetail] = Field(default_factory=list)

    chapters: list[Chapter]  # 固定 12 项
    claim_mappings: list[ClaimMapping] = Field(default_factory=list)
    branch_statuses: list[BranchStatus] = Field(default_factory=list)
    removed_claims: list[RemovedClaim] = Field(default_factory=list)

    versions: Versions
    llm_usage_flag: bool = False       # AI 生成内容标识（v4.0 §6.4/N7）
    synthetic_flag: bool = False       # SYNTHETIC/DEMO 标记全程保留

    review: Optional[ReviewRecord] = None

    # D 正式 schema 差异留痕（provisional 迁移落点，v4.0 §2.6）
    contract_ext: dict = Field(default_factory=dict)

    generated_at: Optional[datetime] = None

    @property
    def is_approved(self) -> bool:
        return self.review is not None and self.review.decision == "APPROVE"
