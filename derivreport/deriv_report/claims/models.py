"""claims/models.py：ResearchClaim 结构化输出模型（v4.0 §9.1）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ResearchClaim(BaseModel):
    """一条可核验的研究主张。"""

    claim_id: str
    section_id: str
    claim_text: str  # 数值全占位符 + 事实全锚点
    subsection: str = ""  # 小节标题，如 "3.1 宏观因素"
    role: Literal["lead", "body"] = "body"  # lead=章节导语 / body=分节论述
    claim_type: Literal[
        "FACT", "MODEL_RESULT", "MODEL_INTERPRETATION", "CASE_CONCLUSION", "DISCLAIMER"
    ]
    criticality: Literal["BLOCKING", "REMOVABLE", "RETRYABLE"] = "BLOCKING"
    anchor_refs: list[str] = Field(default_factory=list)


class ResearchClaimList(BaseModel):
    """N2 输出：一组主张。"""

    claims: list[ResearchClaim]
