"""verify/disclosure.py：模型披露核验（免责声明模板匹配）。"""

from __future__ import annotations

# 免责声明必须整段引用（v4.0 §1.3 合规红线）
DISCLAIMER_REQUIRED = "不构成任何投资或交易建议"


def check_disclaimer(text: str) -> bool:
    """免责声明模板匹配：必须包含固定措辞。"""
    return DISCLAIMER_REQUIRED in text
