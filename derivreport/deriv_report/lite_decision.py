"""精炼版决策/披露字段适配：读取上游交接包中的推荐、换模披露与动态窗口。

上游字段可能出现在 parameters 顶层或 decision/decision_view 下，字段命名在不同版本间
存在别名；本模块统一做容错提取，供指标层、主张层与渲染层共用。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any


def _pick(mapping: dict, keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value is not None and value != "":
            return value
    return None


def _candidate_id(value: Any) -> str:
    if isinstance(value, dict):
        for key in ("id", "candidate_id", "plan_id", "row_id", "value", "selected", "label"):
            if value.get(key) not in (None, ""):
                return str(value[key])
        return ""
    return str(value) if value not in (None, "") else ""


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float, Decimal)):
        return value != 0
    text = str(value).strip().lower()
    return text not in {
        "", "0", "false", "none", "null", "no", "ok", "normal", "none_risk", "available",
        "low", "medium", "sufficient", "high", "fine", "good", "routine", "monitor",
        "not_required", "no_review", "not_needed",
    }


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, dict):
        for key in (
            "value", "sensitivity", "net", "exposure", "amount", "tonnes", "tons",
            "net_tonnes", "net_tons", "quantity", "remaining_tonnes", "future_exposure",
            "current_sensitivity", "current_net", "future_net",
        ):
            if key in value:
                return _decimal(value[key])
        return None
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    text = str(value).replace(",", "").strip()
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        match = re.search(r"-?\d+(?:\.\d+)?", text)
        if not match:
            return None
        try:
            return Decimal(match.group(0))
        except InvalidOperation:
            return None


def _decision_container(params: dict) -> dict:
    for key in ("recommendation", "decision_view", "decision"):
        value = params.get(key)
        if isinstance(value, dict):
            nested = value.get("recommendation")
            if key != "recommendation" and isinstance(nested, dict):
                return nested
            return value
    return {}


def extract_recommendation(params: dict) -> dict:
    """提取模型首选/备选及主导性复核标记。"""
    raw = params.get("recommendation")
    if raw is None:
        raw = _decision_container(params)
    if not raw:
        return {"primary_id": "", "alternative_id": "", "dominated": False, "ai_stronger": None}

    primary = ""
    alternative = ""
    if isinstance(raw, list):
        for idx, item in enumerate(raw):
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or item.get("type") or item.get("kind") or "").lower()
            cid = _candidate_id(item)
            if not cid:
                continue
            if "primary" in role or "首选" in role or (idx == 0 and not primary and not role):
                primary = primary or cid
            elif "alternative" in role or "备选" in role or (idx == 1 and not alternative and not role):
                alternative = alternative or cid
        return {"primary_id": primary, "alternative_id": alternative, "dominated": False, "ai_stronger": None}

    if not isinstance(raw, dict):
        return {"primary_id": "", "alternative_id": "", "dominated": False, "ai_stronger": None}

    primary = _candidate_id(_pick(raw, (
        "primary_id", "primary", "recommended_id", "recommended",
        "model_primary_id", "model_primary", "top_id", "top", "choice_id", "choice",
    )))
    alternative = _candidate_id(_pick(raw, (
        "alternative_id", "alternative", "runner_up_id", "runner_up",
        "second_id", "second", "backup_id", "backup",
        "model_alternative_id", "model_alternative",
    )))

    dominated_raw = _pick(raw, ("dominated", "is_dominated", "dominated_flag"))
    dominated = dominated_raw is True or str(dominated_raw).strip().lower() in {"true", "1", "yes"}

    stronger_raw = _pick(raw, (
        "ai_stronger", "ai_stronger_count", "stronger_count", "stronger",
        "better_count", "dominated_count", "better_plans", "dominated_by_count",
    ))
    stronger = None
    if isinstance(stronger_raw, (list, tuple, set)):
        stronger = len(stronger_raw)
    elif isinstance(stronger_raw, dict):
        value = _pick(stronger_raw, ("count", "value", "n", "total"))
        if value is not None:
            try:
                stronger = int(float(str(value)))
            except (TypeError, ValueError):
                stronger = len(stronger_raw)
        else:
            stronger = len(stronger_raw)
    elif stronger_raw is not None:
        try:
            stronger = int(float(str(stronger_raw)))
        except (TypeError, ValueError):
            stronger = None
    if dominated and stronger is None:
        stronger = 0
    if stronger is not None and stronger > 0:
        dominated = True
    return {"primary_id": primary, "alternative_id": alternative,
            "dominated": dominated, "ai_stronger": stronger}


def select_alternative(params: dict, numeric_fields: dict, focus_id: str,
                       rows: list[dict]) -> tuple[dict, str]:
    """按模型指定备选优先，缺省时退回按最差经营贡献选择；返回 (row, 来源说明)。"""
    by_id = {str(row.get("id")): row for row in rows if row.get("id") is not None}
    rec = extract_recommendation(params)
    primary_id = rec.get("primary_id") or ""
    alt_id = rec.get("alternative_id") or ""

    def _row_for(candidate: str) -> dict | None:
        if not candidate:
            return None
        if candidate in by_id:
            return by_id[candidate]
        return next((row for row in rows if str(row.get("label") or "") == candidate), None)

    alt_row = _row_for(alt_id)
    primary_row = _row_for(primary_id)
    if alt_row is not None and str(alt_row.get("id")) not in (focus_id, "BASELINE"):
        return alt_row, "模型指定备选"
    if primary_row is not None and str(primary_row.get("id")) not in (focus_id, "BASELINE"):
        if focus_id == alt_id or focus_id == "BASELINE" or (alt_row is not None and str(alt_row.get("id")) == focus_id):
            return primary_row, "模型首选"
    others = [row for row in rows if str(row.get("id")) not in (focus_id, "BASELINE")]
    if not others:
        return {}, ""
    chosen = max(
        others,
        key=lambda row: (numeric_fields.get(str(row.get("prefix") or "") + "worst").value
                         if numeric_fields.get(str(row.get("prefix") or "") + "worst") is not None
                         else Decimal("-1e30")),
    )
    return chosen, "按最差经营贡献选取"


def extract_pricing_disclosure(params: dict) -> tuple[dict, dict]:
    """返回 (pricing_disclosure, pricing_check)。"""
    container = _decision_container(params)
    disclosure = params.get("pricing_disclosure")
    check = params.get("pricing_check")
    if not isinstance(disclosure, dict):
        disclosure = container.get("pricing_disclosure") if isinstance(container.get("pricing_disclosure"), dict) else {}
    if not isinstance(check, dict):
        check = container.get("pricing_check") if isinstance(container.get("pricing_check"), dict) else {}
    return disclosure or {}, check or {}


def _window_key(raw_key: Any, params: dict) -> str:
    text = str(raw_key or "")
    lower = text.lower()
    if "near" in lower or "近" in text:
        return "near"
    if "far" in lower or "远" in text:
        return "far"
    for period in params.get("periods") or []:
        if str(period.get("date")) == text or str(period.get("key")) == text:
            return str(period.get("key") or lower)
    return lower or "window"


def _entry_flag(entry: dict, tokens: tuple[str, ...]) -> bool:
    return any(_truthy(value) for key, value in entry.items()
               if any(token in str(key).lower() for token in tokens))


def _deep_flag(value: Any, tokens: tuple[str, ...]) -> bool:
    if isinstance(value, dict):
        for key, child in value.items():
            if any(token in str(key).lower() for token in tokens) and _truthy(child):
                return True
            if _deep_flag(child, tokens):
                return True
        return False
    if isinstance(value, list):
        return any(_deep_flag(child, tokens) for child in value)
    if isinstance(value, str):
        lowered = value.lower()
        return any(token in lowered for token in tokens)
    return False


def _normalize_entry(entry: dict, raw_key: Any, params: dict, *, global_priority: str = "",
                     global_quote: Any = None) -> dict:
    key = _window_key(entry.get("key") or entry.get("window") or entry.get("period")
                      or entry.get("name") or raw_key, params)

    def pick(*names: str) -> Any:
        for name in names:
            if entry.get(name) is not None:
                return entry.get(name)
        return None

    current = _decimal(pick(
        "current_sensitivity", "current_net_sensitivity", "current_net",
        "current_exposure", "current", "net_sensitivity", "now_sensitivity",
        "current_net_exposure", "current_sensitive", "current_sensitivity_tonnes",
        "current_net_tonnes", "current_net_tons",
    ))
    future = _decimal(pick(
        "future_exposure", "future_remaining_exposure", "remaining_exposure",
        "future_net", "future", "remaining", "after_first_observation",
        "future_sensitivity", "future_net_exposure", "future_remaining",
        "future_exposure_tonnes", "future_remaining_tonnes", "future_net_tonnes",
        "remaining_tonnes", "remaining_net",
    ))
    priority_raw = pick("priority", "review_priority", "priority_review", "preferred",
                        "is_priority", "priority_window", "review_flag")
    priority = _truthy(priority_raw)
    if not priority and global_priority:
        priority = key == _window_key(global_priority, params) or str(global_priority).lower() in key
    quote_raw = pick("independent_quote", "independent_quote_suggested",
                     "suggest_independent_quote", "quote_required", "need_quote",
                     "quote_suggestion", "quote_recommendation")
    independent_quote = _truthy(quote_raw)
    if not independent_quote and _truthy(global_quote) and (not global_priority or priority):
        independent_quote = True
    grid_tokens = ("grid", "precision", "格点", "精度")
    reversal_tokens = ("reversal", "reverse", "flip", "sign_change", "方向反转", "方向变化", "反转")
    grid_issue = _deep_flag(entry, grid_tokens)
    direction_reversal = _deep_flag(entry, reversal_tokens)
    assumptions = pick("assumptions", "assumption", "condition", "conditions", "basis", "note")
    label = pick("label", "period_label", "name")
    return {
        "key": key,
        "label": str(label) if label else "",
        "current": current,
        "future": future,
        "priority": priority,
        "independent_quote": independent_quote,
        "assumptions": assumptions,
        "grid_issue": grid_issue,
        "direction_reversal": direction_reversal,
        "raw": entry,
    }


def normalize_dynamic_windows(params: dict) -> list[dict]:
    """把 dynamic_windows / exposure_windows 归一化为期间列表。"""
    raw = params.get("dynamic_windows") or params.get("exposure_windows")
    container = _decision_container(params)
    if not raw:
        raw = container.get("dynamic_windows") or container.get("exposure_windows")
    if not raw:
        return []
    global_priority = ""
    global_quote = None
    entries: list[tuple[Any, dict]] = []
    if isinstance(raw, dict):
        global_priority = str(raw.get("priority_window") or raw.get("review_priority_window")
                               or raw.get("priority") or "")
        global_quote = raw.get("independent_quote")
        inner = raw.get("windows") if isinstance(raw.get("windows"), (list, dict)) else raw
        if isinstance(inner, dict):
            window_like = any(key in inner for key in (
                "current", "current_sensitivity", "current_net", "future",
                "future_exposure", "remaining", "window", "period",
            ))
            if window_like:
                entries.append((inner.get("key") or inner.get("window") or inner.get("period"), inner))
            else:
                skip = {"priority_window", "review_priority_window", "priority",
                        "independent_quote", "assumptions", "assumption", "note", "summary"}
                for key, value in inner.items():
                    if key in skip:
                        continue
                    if isinstance(value, dict):
                        entries.append((key, value))
        elif isinstance(inner, list):
            for item in inner:
                if isinstance(item, dict):
                    entries.append((item.get("key") or item.get("window") or item.get("period"), item))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                entries.append((item.get("key") or item.get("window") or item.get("period"), item))

    result: list[dict] = []
    seen: set[str] = set()
    for raw_key, entry in entries:
        normalized = _normalize_entry(entry, raw_key, params,
                                      global_priority=global_priority, global_quote=global_quote)
        key = normalized["key"]
        if key in seen:
            suffix = 2
            while f"{key}_{suffix}" in seen:
                suffix += 1
            key = f"{key}_{suffix}"
            normalized["key"] = key
        seen.add(key)
        result.append(normalized)
    return result


def disclosure_risk_flags(disclosure: dict, check: dict, windows: list[dict]) -> dict:
    """检测换模披露/动态窗口中与精度、方向反转相关的复核标记。"""
    grid_tokens = ("grid", "precision", "格点", "精度")
    reversal_tokens = ("reversal", "reverse", "flip", "sign_change", "方向反转", "方向变化", "反转")
    grid = any(w.get("grid_issue") for w in windows) or _deep_flag(disclosure, grid_tokens) or _deep_flag(check, grid_tokens)
    reversal = any(w.get("direction_reversal") for w in windows) or _deep_flag(disclosure, reversal_tokens) or _deep_flag(check, reversal_tokens)
    return {"grid_issue": bool(grid), "direction_reversal": bool(reversal)}
