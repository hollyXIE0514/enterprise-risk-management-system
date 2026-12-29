"""精炼版合约与期间事实层。

从上游 LogicalView 的估值参数、组成腿和合约条款构建一份确定性的方案事实，
供指标映射、正文/表格文案与发布前合约一致性校验共同使用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from .contracts.logical import DirectionCode, LogicalView, ValueWithMeta

_OPTION_TYPES = ("CALL", "PUT")
_PERIOD_LABELS = {"near": "近端", "far": "远端", "mid": "中段", "long": "远端"}


@dataclass
class PeriodFact:
    key: str
    label: str
    date: str | None = None
    names: list[str] = field(default_factory=list)
    exposure: ValueWithMeta | None = None


@dataclass
class PartFact:
    period_key: str
    period_label: str
    name: str
    quantity_key: str
    quantity: Decimal
    volume: ValueWithMeta


@dataclass
class LegFact:
    index: int
    side: str
    option_type: str
    product: str
    name: str
    period_key: str
    period_label: str
    period_date: str | None
    barrier: bool
    quantity: Decimal | None
    exercise_style: str
    raw_leg: Any = field(repr=False, default=None)

    @property
    def is_option(self) -> bool:
        return self.option_type in _OPTION_TYPES

    @property
    def is_future(self) -> bool:
        return not self.is_option

    @property
    def role_key(self) -> str:
        if not self.is_option:
            return "FUTURE"
        return f"{self.side}_{self.option_type}"


@dataclass
class PlanFacts:
    multi: bool
    direction: DirectionCode
    underlying: str
    company: str
    focus_id: str
    selected_id: str | None
    selected: bool
    is_compare_only: bool
    is_baseline: bool
    is_futures_only: bool
    structure: str
    subject: str
    periods: dict[str, PeriodFact]
    period_order: list[str]
    parts: list[PartFact]
    legs: list[LegFact]
    covered_by_period: dict[str, ValueWithMeta]
    exposures: dict[str, ValueWithMeta]
    has_option_legs: bool
    has_sell_leg: bool
    has_sell_put: bool
    has_sell_call: bool
    has_buy_call: bool
    has_buy_put: bool
    has_barrier: bool
    has_collar: bool
    collar_periods: set[str]
    has_asian: bool
    has_barrier_detail: bool

    # ---- 便捷查询 ----
    @property
    def option_legs(self) -> list[LegFact]:
        return [leg for leg in self.legs if leg.is_option]

    @property
    def futures_legs(self) -> list[LegFact]:
        return [leg for leg in self.legs if leg.is_future]

    @property
    def option_count(self) -> int:
        return len(self.option_legs)

    def covered_quantity(self) -> Decimal:
        return sum((vm.value for vm in self.covered_by_period.values()), Decimal(0))

    def coverage_for(self, period_key: str) -> ValueWithMeta | None:
        return self.covered_by_period.get(period_key)

    def exposure_for(self, period_key: str) -> ValueWithMeta | None:
        return self.exposures.get(period_key)

    def period_label(self, period_key: str) -> str:
        period = self.periods.get(period_key)
        return period.label if period else _PERIOD_LABELS.get(period_key, period_key)

    def part_names(self, period_key: str | None = None) -> list[str]:
        return [
            part.name
            for part in self.parts
            if period_key is None or part.period_key == period_key
        ]

    def role_keys(self, period_key: str | None = None) -> set[str]:
        legs = self.legs if period_key is None else [l for l in self.legs if l.period_key == period_key]
        return {leg.role_key for leg in legs}

    def has_period_part(self, period_key: str) -> bool:
        return any(part.period_key == period_key for part in self.parts)

    def summary(self) -> dict[str, Any]:
        """可脱敏写入校验记录的合约事实摘要。"""
        return {
            "focus_id": self.focus_id,
            "selected_id": self.selected_id,
            "structure": self.structure,
            "periods": [
                {
                    "key": key,
                    "label": self.periods[key].label,
                    "date": self.periods[key].date,
                    "parts": [part.name for part in self.parts if part.period_key == key],
                    "roles": sorted(self.role_keys(key)),
                }
                for key in self.period_order
            ],
            "roles": sorted(self.role_keys()),
            "has_sell_leg": self.has_sell_leg,
            "has_collar": self.has_collar,
            "has_barrier": self.has_barrier,
        }


def _qty(value: Any) -> Decimal | None:
    if value is None:
        return None
    raw = value.value if isinstance(value, ValueWithMeta) else value
    try:
        return Decimal(str(raw))
    except Exception:
        return None


def _matched_collar_periods(legs: list[LegFact], direction: DirectionCode) -> set[str]:
    """同一产品与期间内，保护腿与卖出补贴腿方向和数量匹配才认定领口。"""
    groups: dict[tuple[str, str], list[LegFact]] = {}
    for leg in legs:
        if not leg.is_option:
            continue
        groups.setdefault((leg.period_key, leg.product or "未分组"), []).append(leg)
    protect_role = "BUY_CALL" if direction == DirectionCode.INPUT_COST else "BUY_PUT"
    sell_role = "SELL_PUT" if direction == DirectionCode.INPUT_COST else "SELL_CALL"
    matched: set[str] = set()
    for (period_key, _product), group in groups.items():
        protect = [leg for leg in group if leg.role_key == protect_role and leg.quantity is not None]
        sold = [leg for leg in group if leg.role_key == sell_role and leg.quantity is not None]
        for p in protect:
            for s in sold:
                if p.quantity and s.quantity and p.quantity > 0 and s.quantity > 0:
                    if abs(p.quantity - s.quantity) <= max(p.quantity, s.quantity) * Decimal("0.01"):
                        matched.add(period_key)
    return matched


def build_plan_facts(view: LogicalView) -> PlanFacts:
    """构建当前展示方案的事实；结构或期间无法可靠映射时显式失败。"""
    from .render.labels import commodity_zh, company_short

    params = view.pricing_result.parameters or {}
    nf = view.pricing_result.numeric_fields
    multi = bool(params.get("rows") and params.get("focus") and params.get("periods"))
    direction = view.risk_paths[0].exposure_direction if view.risk_paths else DirectionCode.INPUT_COST
    underlying = commodity_zh(view) or view.company_profile.company_name or "标的"
    company = company_short(view) or view.company_profile.company_name or ""
    underlying = underlying.split("（")[0].split("(")[0]

    periods: dict[str, PeriodFact] = {}
    period_order: list[str] = []
    key_by_date: dict[str, str] = {}
    for item in params.get("periods") or []:
        key = str(item.get("key") or "").strip()
        date = item.get("date")
        if not key:
            continue
        label = _PERIOD_LABELS.get(key, key)
        names = [str(x) for x in (item.get("names") or [])]
        periods[key] = PeriodFact(key=key, label=label, date=str(date) if date else None,
                                  names=names, exposure=nf.get(key))
        period_order.append(key)
        if date:
            key_by_date[str(date)] = key

    selected_raw = params.get("selected")
    selected_id = str(selected_raw) if selected_raw not in (None, "") else None
    focus_id = str(params.get("focus") or selected_id or "")
    rows = params.get("rows") or []
    focus_row = next((r for r in rows if r.get("id") == focus_id), None)
    if focus_row is None:
        raise ValueError("精炼版无法定位当前展示方案")
    is_baseline = focus_id == "BASELINE" or (not (focus_row.get("parts") or []) and "不新增" in str(focus_row.get("label", "")))
    is_compare_only = selected_id is None
    if not multi:
        is_compare_only = False

    contracts = params.get("contracts") or []
    legs_raw = list(view.contract_terms.legs)
    aligned_contracts: list[dict] = []
    if contracts and len(contracts) == len(legs_raw):
        aligned_contracts = [dict(c) for c in contracts]
    else:
        aligned_contracts = [{} for _ in legs_raw]

    parts: list[PartFact] = []
    covered_by_period: dict[str, ValueWithMeta] = {}
    missing: list[str] = []
    if multi:
        for part in focus_row.get("parts") or []:
            raw_period = str(part.get("period") or "")
            key = key_by_date.get(raw_period) or (raw_period if raw_period in periods else None)
            if key is None:
                missing.append(f"期间无法映射（{raw_period or '空'}）")
                continue
            qkey = str(part.get("quantity") or "")
            vm = nf.get(qkey)
            value = _qty(vm)
            if vm is None or value is None or not isinstance(vm, ValueWithMeta):
                missing.append(f"缺少数量字段 {qkey or '空'}（{raw_period}）")
                continue
            name = str(part.get("name") or (periods[key].names[0] if periods[key].names else key))
            parts.append(PartFact(period_key=key, period_label=periods[key].label,
                                  name=name, quantity_key=qkey, quantity=value, volume=vm))
            covered_by_period[key] = _sum_value(covered_by_period.get(key), vm, value)
        if missing:
            raise ValueError("精炼版必需数据缺失：" + "；".join(missing))

    leg_facts: list[LegFact] = []
    for idx, leg in enumerate(legs_raw):
        meta = aligned_contracts[idx] if idx < len(aligned_contracts) else {}
        product = str(meta.get("product") or meta.get("name") or getattr(leg, "product", "") or "")
        name = str(meta.get("name") or product or "")
        period_key = str(meta.get("period") or "")
        period_date = str(meta.get("expiry") or "") or None
        if period_key not in periods and period_date in key_by_date:
            period_key = key_by_date[period_date]
        if not period_key and multi:
            # 单期来源可能只给到期日；从期间表按日期反查
            period_key = next((p.key for p in periods.values() if p.date == period_date), "")
        option_type = str(getattr(leg, "option_type", "") or "").upper()
        if option_type not in _OPTION_TYPES:
            option_type = "FUTURE"
        side = str(getattr(leg, "side", "") or "").upper() or "BUY"
        barrier_text = product + name + str(meta.get("barrier") or "")
        barrier = bool(meta.get("barrier")) or any(
            token in barrier_text.lower() for token in ("障碍", "敲入", "敲出", "barrier", "knock")
        )
        qty = _qty(getattr(leg, "notional", None))
        leg_facts.append(
            LegFact(
                index=idx + 1,
                side=side,
                option_type=option_type,
                product=product or name or "未命名结构",
                name=name or product or "未命名合约",
                period_key=period_key or ("全期" if not multi else ""),
                period_label=_PERIOD_LABELS.get(period_key, period_key or ("全期" if not multi else "")),
                period_date=period_date,
                barrier=barrier,
                quantity=qty,
                exercise_style=str(getattr(leg, "exercise_style", "") or ""),
                raw_leg=leg,
            )
        )

    option_legs = [leg for leg in leg_facts if leg.is_option]
    future_legs = [leg for leg in leg_facts if leg.is_future]
    has_buy_call = any(leg.role_key == "BUY_CALL" for leg in option_legs)
    has_buy_put = any(leg.role_key == "BUY_PUT" for leg in option_legs)
    has_sell_put = any(leg.role_key == "SELL_PUT" for leg in option_legs)
    has_sell_call = any(leg.role_key == "SELL_CALL" for leg in option_legs)
    has_sell_leg = has_sell_put or has_sell_call
    has_barrier = any(leg.barrier for leg in leg_facts)
    has_asian = any(token in (leg.product + leg.name) for leg in leg_facts
                    for token in ("亚式", "均价"))
    collar_periods = _matched_collar_periods(leg_facts, direction)
    has_collar = bool(collar_periods)
    has_option_legs = bool(option_legs)
    is_futures_only = (not is_baseline) and bool(future_legs) and not has_option_legs and not multi
    if multi and not is_baseline:
        is_futures_only = bool(future_legs) and not has_option_legs
    if not legs_raw and not is_baseline:
        is_futures_only = False

    if parts:
        structure = "与".join(part.name for part in parts)
    else:
        structure = str(focus_row.get("label") or "")
    if not structure:
        if is_baseline:
            structure = "不新增套保"
        elif option_legs:
            labels = {
                "BUY_CALL": "买入看涨", "BUY_PUT": "买入看跌",
                "SELL_CALL": "卖出看涨", "SELL_PUT": "卖出看跌",
            }
            names = []
            for leg in option_legs:
                label = labels[leg.role_key]
                if label not in names:
                    names.append(label)
            structure = "与".join(names) + ("（领口）" if has_collar else "")
        elif future_legs:
            side = "买入" if future_legs[0].side == "BUY" else "卖出"
            structure = f"{side}期货"
        else:
            structure = "不新增套保"
    if is_compare_only:
        subject = "参考方案"
    elif is_baseline:
        subject = "不新增套保（基准）"
    else:
        subject = "主推方案"

    exposures = {key: period.exposure for key, period in periods.items() if period.exposure is not None}
    return PlanFacts(
        multi=multi,
        direction=direction,
        underlying=underlying,
        company=company,
        focus_id=focus_id,
        selected_id=selected_id,
        selected=selected_id is not None,
        is_compare_only=is_compare_only,
        is_baseline=is_baseline,
        is_futures_only=is_futures_only,
        structure=structure,
        subject=subject,
        periods=periods,
        period_order=period_order,
        parts=parts,
        legs=leg_facts,
        covered_by_period=covered_by_period,
        exposures=exposures,
        has_option_legs=has_option_legs,
        has_sell_leg=has_sell_leg,
        has_sell_put=has_sell_put,
        has_sell_call=has_sell_call,
        has_buy_call=has_buy_call,
        has_buy_put=has_buy_put,
        has_barrier=has_barrier,
        has_collar=has_collar,
        collar_periods=collar_periods,
        has_asian=has_asian,
        has_barrier_detail=has_barrier,
    )


def _sum_value(prev: ValueWithMeta | None, vm: ValueWithMeta, value: Decimal) -> ValueWithMeta:
    if prev is None:
        return vm
    return vm.model_copy(update={"value": prev.value + value})


# ---------------------------------------------------------------------------
# 发布前合约一致性核对（R-01）
# ---------------------------------------------------------------------------

import re as _re

_MAIN_SECTIONS = {"S01", "S05", "S06", "S07"}
_NEGATION_RE = _re.compile(
    r"不含|不产生|不存在|没有|无卖出|无新增|无需|无额外|不涉及|不支付|不承担|不构成|"
    r"并非|不是|而非|不锁定|不设|不采用|不推荐|不新增|仅作|仅供参考|比较基准|"
    r"对照|相比|区别于|不同于|备选|若改用|如改用|其他结构|工具介绍|不适用|"
    r"未配置|未提供|未设置|未安排|未持有|未包含|不提供|不具备"
)
_SENTENCE_SPLIT = _re.compile(r"[。；;！？!?]+")
_CLAUSE_SPLIT = _re.compile(r"[，,：:]+")
_OPTION_ROLES = {"BUY_CALL", "BUY_PUT", "SELL_CALL", "SELL_PUT"}
# 方向与看涨/看跌之间可能夹有行权方式、产品结构等修饰词（如“卖出美式看涨期权”）
_DIRECTION_OPTION_RE = _re.compile(r"(买入|卖出)([^，。；：、\s]{0,8}?)(看涨|看跌)")
_CONJUNCTIONS = ("或", "及", "和", "与", "/", "、")


def _direction_option_mentions(text: str) -> list[tuple[str, str]]:
    mentions: list[tuple[str, str]] = []
    for match in _DIRECTION_OPTION_RE.finditer(text):
        if any(token in match.group(2) for token in _CONJUNCTIONS):
            continue
        side = "BUY" if match.group(1) == "买入" else "SELL"
        option = "CALL" if match.group(3) == "看涨" else "PUT"
        mentions.append((f"{side}_{option}", match.group(0)))
    return mentions


def _period_legs(facts: PlanFacts, period_key: str | None) -> list[LegFact]:
    if not period_key:
        return facts.legs
    return [leg for leg in facts.legs if leg.period_key == period_key]


# 期货持仓陈述：“买入/卖出/为/配置/持有/开仓/新增/建仓”+可选修饰词+“期货”。
# 排除“期货合约价/期货价格/期货行情/期货结算/期货基差”等参考口径（结算说明不是持仓陈述）。
_FUTURE_MENTION_RE = _re.compile(
    r"(买入|卖出|为|配置|持有|开仓|新增|建仓)([^，。；：、\s]{0,6}?)期货"
    r"(?!合约价|价格|价|市场|行情|结算|基差|点)"
)


def _leg_brief(leg: LegFact) -> str:
    side = "买入" if leg.side == "BUY" else "卖出"
    if leg.is_future:
        return f"{side}期货"
    style = {"AMERICAN": "美式", "EUROPEAN": "欧式"}.get((leg.exercise_style or "").upper(), "")
    kind = {"CALL": "看涨", "PUT": "看跌"}.get(leg.option_type, "")
    if kind:
        return f"{side}{style}{kind}期权"
    return f"{side}{leg.product or '合约'}"


def _check_future_positions(facts: PlanFacts, text: str, period_key: str | None,
                            legs: list[LegFact]) -> list[str]:
    """明确持仓陈述必须与实际期货腿一致：期间、期货品种、方向同腿匹配。"""
    problems: list[str] = []
    label = facts.period_label(period_key) if period_key else "本方案"
    for match in _FUTURE_MENTION_RE.finditer(text):
        verb, modifier, phrase = match.group(1), match.group(2), match.group(0)
        want_side = {"买入": "BUY", "卖出": "SELL"}.get(verb)
        if want_side is None:
            # “为卖出期货/持有卖出期货头寸”等复合句：优先从修饰语提取明确买卖方向，
            # 没有明确方向时再依据“防涨/防跌”判断。
            if "卖出" in modifier:
                want_side = "SELL"
            elif "买入" in modifier:
                want_side = "BUY"
            elif "防涨" in modifier:
                want_side = "BUY"
            elif "防跌" in modifier:
                want_side = "SELL"
        futures = [leg for leg in legs if leg.is_future]
        if not futures:
            actual = "、".join(_leg_brief(leg) for leg in legs) or "无合约腿"
            problems.append(
                f"产品/期间：原文“{phrase}”描述期货持仓，但{label}实际为{actual}，未配置期货腿")
        elif want_side and not any(leg.side == want_side for leg in futures):
            actual = "、".join(_leg_brief(leg) for leg in futures)
            problems.append(
                f"方向/期间：原文“{phrase}”与{label}实际期货方向不符（实际为{actual}）")
    return problems


def _check_clause(facts: PlanFacts, clause: str, period_key: str | None) -> list[str]:
    """返回该分句违反的核对维度（空列表表示通过）。"""
    text = clause.strip()
    if not text or _NEGATION_RE.search(text):
        return []
    legs = _period_legs(facts, period_key)
    roles = {leg.role_key for leg in legs}
    option_roles = roles & _OPTION_ROLES
    problems: list[str] = []

    # 领口必须真实存在匹配的买卖腿
    if ("领口" in text or "领式" in text):
        has_collar = (period_key in facts.collar_periods) if period_key else facts.has_collar
        if not has_collar:
            problems.append("结构/期间：描述了不存在的领口结构")

    # 障碍/亚式等条款必须来自实际合约
    if any(token in text for token in ("障碍", "敲入", "敲出")):
        has_barrier = any(leg.barrier for leg in legs)
        if not has_barrier:
            problems.append("产品/期间：描述了不存在的障碍条款")
    if "亚式" in text or "均价" in text:
        has_asian = any(token in (leg.product + leg.name) for leg in legs for token in ("亚式", "均价"))
        if not has_asian:
            problems.append("产品/期间：描述了不存在的亚式条款")

    # 明确方向的期权权利与义务必须与实际合约腿一致（允许方向与品种之间带修饰词）
    direction_labels = {
        "BUY_CALL": "买入看涨", "BUY_PUT": "买入看跌",
        "SELL_CALL": "卖出看涨", "SELL_PUT": "卖出看跌",
    }
    mentions = _direction_option_mentions(text)
    for role, phrase in mentions:
        if role not in roles:
            problems.append(f"方向/产品：描述了不存在的{direction_labels[role]}腿（原文“{phrase}”）")

    # 泛指卖出义务/权利金收入时，实际必须存在卖出腿
    sell_tokens = ("卖出腿", "卖出期权", "卖出义务", "卖出收入", "权利金收入",
                   "承接义务", "被行权", "行权接货", "卖出端")
    if any(token in text for token in sell_tokens):
        if not any(role.startswith("SELL_") for role in roles):
            problems.append("方向/结构：描述了实际不存在的卖出义务或卖出收入")
    if "看涨" in text and not any(role.endswith("_CALL") for role in option_roles):
        if not any(role.endswith("_CALL") for role, _ in mentions):
            problems.append("方向/产品：描述了不存在的看涨腿")
    if "看跌" in text and not any(role.endswith("_PUT") for role in option_roles):
        if not any(role.endswith("_PUT") for role, _ in mentions):
            problems.append("方向/产品：描述了不存在的看跌腿")
    if facts.is_baseline and "期权" in text and "不适用" not in text:
        problems.append("结构：不新增套保不应描述期权权利或义务")
    if (facts.is_futures_only or (facts.is_baseline and not facts.legs)) and option_roles:
        problems.append("结构：不符合实际方案结构")

    # 期货持仓陈述：品种、期间与方向必须与实际期货腿一致
    problems.extend(_check_future_positions(facts, text, period_key, legs))
    return problems


def contract_mismatches_from_texts(
    view: LogicalView,
    items: list[tuple[str, str | None, str]],
) -> list[dict]:
    """按实际合约事实核对主方案章节文本。

    items: (claim_id 或 block_id, section_id, 可见文本)
    工具介绍、备选对比章节不在核对范围，避免把横向比较误判为主方案陈述。
    """
    facts = build_plan_facts(view)
    if facts.is_compare_only:
        # 尚未指定主推方案时，仅对参考方案的实际条款做明显冲突核对
        pass
    findings: list[dict] = []
    period_labels = {period.key: period.label for period in facts.periods.values()}
    for item_id, section_id, raw_text in items:
        if not raw_text:
            continue
        section = (section_id or "").split(".")[0]
        if section not in _MAIN_SECTIONS:
            continue
        for sentence in _SENTENCE_SPLIT.split(raw_text):
            sentence = sentence.strip()
            if not sentence:
                continue
            current_period: str | None = None
            for clause in _CLAUSE_SPLIT.split(sentence):
                found_period = next(
                    (key for key, label in period_labels.items() if label and label in clause),
                    None,
                )
                if found_period:
                    current_period = found_period
                problems = _check_clause(facts, clause, current_period)
                for reason in problems:
                    finding = {
                        "rule_id": "N5_PLAN_CONTRACT_MISMATCH",
                        "severity": "BLOCKING",
                        "claim_id": item_id if str(item_id).startswith("CLAIM-") else None,
                        "block_id": item_id if str(item_id).startswith("B") else None,
                        "section_id": section_id,
                        "dimension": reason.split("：")[0],
                        "reason": f"{reason}：{clause.strip()[:80]}",
                        "facts": facts.summary(),
                    }
                    # 同一主张同一维度只报一次
                    marker = (item_id, reason.split("：")[0])
                    if not any(
                        (f["claim_id"] == marker[0] or f["block_id"] == marker[0])
                        and f["dimension"] == marker[1]
                        for f in findings
                    ):
                        findings.append(finding)
    return findings


def contract_mismatches_claims(view: LogicalView, claims: list[dict]) -> list[dict]:
    items = [
        (str(c.get("claim_id") or c.get("section") or "CLAIM-?"),
         c.get("section") or c.get("section_id"), str(c.get("claim_text") or ""))
        for c in claims
        if c.get("claim_type") != "DISCLAIMER"
    ]
    return contract_mismatches_from_texts(view, items)


def _block_text(block: Any) -> str:
    parts = []
    for segment in getattr(block, "segments", None) or []:
        text = getattr(segment, "v", None)
        if text:
            parts.append(str(text))
        label = getattr(segment, "label", None)
        if not text and label:
            parts.append(str(label))
    return "".join(parts)


def contract_mismatches_doc(view: LogicalView, doc: Any) -> list[dict]:
    items = []
    for block in getattr(doc, "blocks", None) or []:
        if getattr(block, "type", "") != "paragraph":
            continue
        block_id = str(getattr(block, "block_id", "") or "")
        items.append((block_id, getattr(block, "section_id", None) or getattr(block, "chapter_id", ""),
                      _block_text(block)))
    return contract_mismatches_from_texts(view, items)
