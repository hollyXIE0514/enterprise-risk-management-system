"""报告标签层：把逻辑视图里的枚举与代码，翻译成报告使用的中文专业名词。

报告骨架固定，但"企业名 / 品种 / 结构 / 方向"必须随案例变化。所有确定性代码
（表格、图注、副标题、章节问题）都从这里取词，禁止在渲染层写死具体公司或品种。
"""

from __future__ import annotations

from ..contracts.logical import LogicalView

#: 品种代码 → 中文（可按业务扩展）
COMMODITY_ZH: dict[str, str] = {
    "LC": "碳酸锂",
    "CU": "铜",
    "AL": "铝",
    "ZN": "锌",
    "NI": "镍",
    "RB": "螺纹钢",
    "M": "豆粕",
    "Y": "豆油",
    "P": "棕榈油",
}

#: 结构族 → 中文
STRUCTURE_ZH: dict[str, str] = {
    "COLLAR": "领式",
    "VANILLA": "香草",
    "VANILLA_CALL": "看涨",
    "VANILLA_PUT": "看跌",
    "SPREAD": "价差",
    "ACCUMULATOR": "累购",
    "CUSTOM": "自定义",
}

#: 赔付方向 → 中文风险描述
DIRECTION_ZH: dict[str, str] = {
    "PAY_ON_UP": "采购成本上行",
    "PAY_ON_DOWN": "售价下行",
}

SIDE_ZH = {"BUY": "买入", "SELL": "卖出"}
OPTION_ZH = {"CALL": "看涨", "PUT": "看跌"}
STYLE_ZH = {"EUROPEAN": "欧式", "AMERICAN": "美式"}


def company_short(view: LogicalView) -> str:
    prof = view.company_profile
    name = prof.name_short or prof.company_name or ""
    for suffix in ("股份有限公司", "集团有限公司", "有限公司", "集团"):
        if name.endswith(suffix) and len(name) > len(suffix):
            name = name[: -len(suffix)]
            break
    return name or prof.company_id or "本企业"


def commodity_zh(view: LogicalView) -> str:
    code = (view.contract_terms.underlying or "").upper()
    if code in COMMODITY_ZH:
        return COMMODITY_ZH[code]
    material = view.company_profile.key_raw_material or ""
    return material or code or "标的"


def structure_zh(view: LogicalView) -> str:
    ct = view.contract_terms
    itype = (ct.instrument_type or "").upper()
    if itype in STRUCTURE_ZH:
        return STRUCTURE_ZH[itype]
    if itype.startswith("VANILLA"):
        return "看涨" if "CALL" in itype else "看跌"
    sides = [leg.option_type or "" for leg in ct.legs]
    if not sides:
        return "期权"
    if len(ct.legs) >= 2:
        return "领式" if {"CALL", "PUT"} & set(sides) else "组合"
    return OPTION_ZH.get(sides[0].upper(), "期权")


def legs_text(view: LogicalView) -> str:
    parts = []
    for leg in view.contract_terms.legs:
        side = SIDE_ZH.get((leg.side or "").upper(), "")
        opt = OPTION_ZH.get((leg.option_type or "").upper(), "")
        if side or opt:
            parts.append(f"{side}{opt}")
    return " + ".join(parts)


def structure_detail(view: LogicalView) -> str:
    """例：欧式领式（买入看涨 + 卖出看跌）"""
    ct = view.contract_terms
    style = STYLE_ZH.get((ct.exercise_style or "").upper(), "")
    head = f"{style}{structure_zh(view)}期权" if style else f"{structure_zh(view)}期权"
    legs = legs_text(view)
    return f"{head}（{legs}）" if legs else head


def direction_zh(view: LogicalView) -> str:
    return DIRECTION_ZH.get(view.contract_terms.payoff_direction or "", "价格波动")


def subtitle(view: LogicalView) -> str:
    code = view.contract_terms.underlying or ""
    return f"{commodity_zh(view)}（{code}）{direction_zh(view)}风险的对冲策略评估"


def payoff_note(view: LogicalView) -> str:
    for leg in view.contract_terms.legs:
        if (leg.side or "").upper() == "SELL" and (leg.option_type or "").upper() == "PUT":
            return "卖出看跌腿义务"
    return "权利金上限"


def coverage_note(view: LogicalView) -> str:
    months = view.risk_paths[0].coverage_period_months if view.risk_paths else None
    return f"覆盖期约 {months} 个月" if months else "覆盖期与采购窗口对齐"
