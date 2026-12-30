"""上游估值模型（定价方法）在 HAA 档案中的保真展示。"""

from __future__ import annotations

MODEL_LABELS = {
    "CONDITIONAL_PATH_MONTE_CARLO": "条件路径蒙特卡洛",
    "MONTE_CARLO": "蒙特卡洛",
    "BLACK76": "Black-76",
    "BLACK_76": "Black-76",
    "BLACK-SCHOLES": "Black-Scholes",
    "BLACKSCHOLES": "Black-Scholes",
    "FORWARD_DCF": "远期现金流折现（DCF）",
    "DCF": "现金流折现（DCF）",
    "BINOMIAL": "二叉树",
}


def from_terms(terms: dict | None) -> str:
    """从上游合约条款提取定价模型代码，保留所有不同模型（多腿期权可能共用）。"""
    terms = terms or {}
    found: list[str] = []

    def add(value) -> None:
        if not isinstance(value, str):
            return
        code = value.strip()
        if code and code.upper() not in [item.upper() for item in found]:
            found.append(code)

    for key in ("valuation_model", "pricing_model", "valuation_method", "model"):
        add(terms.get(key))
    components = terms.get("components") if isinstance(terms.get("components"), list) else []
    for component in components:
        if isinstance(component, dict):
            for key in ("model", "valuation_model", "pricing_model"):
                add(component.get(key))
    return ",".join(found)


def label(model_text: str | None) -> str:
    text = str(model_text or "").strip()
    if not text:
        return "上游未提供"
    items = [part.strip() for part in text.replace(";", ",").replace("、", ",").split(",") if part.strip()]
    return "、".join(MODEL_LABELS.get(item.upper(), item) for item in items) or "上游未提供"
