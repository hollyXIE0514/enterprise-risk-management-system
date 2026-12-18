"""quality/anchors.py：锚点解析与校验（N3 辩论与质量回归共用）。

支持三种写法等价：
- `{{mr:CALC-001.price}}`（占位符外壳）
- `mr:CALC-001.price`
- `CALC-001.price` / `RP-001`
"""

from __future__ import annotations

from ..contracts.logical import LogicalView
from ..render.placeholders import PlaceholderResolver


_PREFIX_NS = {
    "CASE-": "case",
    "FACT-": "fact",
    "EV-": "ctx",
    "SNP-": "snap",
    "SNAP-": "snap",
    "CALC-": "mr",
    "SCN-": "mr",
    "CHK-": "mr",
    "RP-": "path",
}


def normalize_anchor(anchor: str) -> tuple[str, str]:
    """→ (命名空间, 主体)。无显式命名空间时按 ID 前缀推断（CASE-/FACT-/EV-/CALC-…）。"""
    text = (anchor or "").strip()
    if text.startswith("{{") and text.endswith("}}"):
        text = text[2:-2]

    ns = ""
    if ":" in text or "：" in text:
        ns, text = text.replace("：", ":").split(":", 1)
        ns = ns.strip()

    body = text.replace(":", ".").strip()
    if not ns:
        upper = body.upper()
        for prefix, inferred in _PREFIX_NS.items():
            if upper.startswith(prefix):
                ns = inferred
                break
        else:
            ns = "mr"
    return ns, body


def build_catalog(view: LogicalView) -> dict:
    """给 LLM 的可用锚点目录（只有 id 与字段名，不含数值）。"""
    resolver = PlaceholderResolver(view)
    return {
        "model": {rid: sorted(fields.keys()) for rid, fields in resolver.mr.items()},
        "case": sorted(resolver.cases.keys()),
        "fact": sorted(resolver.facts.keys()),
        "path": sorted(p.path_id for p in view.risk_paths),
    }


def path_ids(view: LogicalView) -> set[str]:
    return {p.path_id for p in view.risk_paths}


def anchor_ok(anchor: str, resolver: PlaceholderResolver, paths: set[str]) -> bool:
    ns, body = normalize_anchor(anchor)
    if not body:
        return False

    if body in paths:
        return True
    if ns == "case":
        if body in resolver.cases:
            return True
        case_id, _, field = body.partition(".")
        record = resolver.cases.get(case_id)
        if record is None:
            return False
        return not field or getattr(record, field, None) is not None
    if ns == "fact":
        return body in resolver.facts
    if ns == "snap":
        return body.partition(".")[0] in resolver.snap
    if ns == "ctx":
        ev_id, _, field = body.partition(".")
        item = resolver.ctx.get(ev_id)
        if item is None:
            return False
        return not field or getattr(item, field, None) is not None
    # mr
    run_id, _, field = body.partition(".")
    if not field:
        return run_id in resolver.mr or run_id in paths
    return field in (resolver.mr.get(run_id) or {})


def needs_anchor(claim: dict) -> bool:
    """哪些主张必须带锚点。

    免责声明是固定话术；章节导语（lead + MODEL_INTERPRETATION）是结构过渡，
    不作事实断言，可以不带锚点。其余一律要求。
    """
    if claim.get("claim_type") == "DISCLAIMER":
        return False
    if claim.get("role") == "lead" and claim.get("claim_type") == "MODEL_INTERPRETATION":
        return False
    return True


def anchor_stats(claims: list[dict], view: LogicalView) -> dict:
    """锚点总量 / 可解析量 / 无锚点主张（按 needs_anchor 口径）。"""
    resolver = PlaceholderResolver(view)
    paths = path_ids(view)

    total = 0
    valid = 0
    bad: list[str] = []
    without: list[str] = []

    for claim in claims:
        refs = claim.get("anchor_refs") or []
        if not refs and needs_anchor(claim):
            without.append(claim.get("claim_id", ""))
        for ref in refs:
            total += 1
            if anchor_ok(ref, resolver, paths):
                valid += 1
            else:
                bad.append(f"{claim.get('claim_id')}:{ref}")

    return {
        "total": total,
        "valid": valid,
        "invalid": bad[:20],
        "invalid_count": len(bad),
        "rate": round(valid / total, 4) if total else 0.0,
        "claims_without_anchor": without,
    }


# ---------------------------------------------------------------------------
# 字段目录校验与自动修复（生成期，v8-C）
# ---------------------------------------------------------------------------


def _match_name(value: str, candidates) -> str | None:
    """大小写不敏感匹配，返回候选里的原始写法。"""
    lowered = (value or "").lower()
    for candidate in candidates:
        if candidate.lower() == lowered:
            return candidate
    return None


def anchor_valid_in_catalog(anchor: str, catalog: dict) -> bool:
    """按字段目录判断锚点是否存在（**大小写敏感**，与守卫 E10 口径一致）。

    无法校验的命名空间（snap/static）视为合法。
    """
    ns, body = normalize_anchor(anchor)
    if not body:
        return False

    mr = catalog.get("mr") or {}
    cases = catalog.get("case") or {}
    facts = catalog.get("fact") or []
    ctx = catalog.get("ctx") or {}

    if ns == "mr":
        run_id, _, field = body.partition(".")
        if run_id not in mr:
            return False
        return bool(field) and field in mr[run_id]
    if ns == "case":
        if body in cases:
            return True
        case_id, _, field = body.partition(".")
        allowed = cases.get(case_id)
        if allowed is None:
            return False
        return not field or field in allowed
    if ns == "fact":
        return body in facts
    if ns == "ctx":
        ev_id, _, field = body.partition(".")
        allowed = ctx.get(ev_id)
        if allowed is None:
            return False
        return not field or field in allowed
    return True  # snap / static：目录未提供，跳过校验


def suggest_anchor(anchor: str, catalog: dict) -> str | None:
    """给出可修复的规范写法（补前缀 / 字段大小写），修不了返回 None。"""
    ns, body = normalize_anchor(anchor)
    if not body:
        return None

    mr = catalog.get("mr") or {}
    cases = catalog.get("case") or {}
    facts = catalog.get("fact") or []
    ctx = catalog.get("ctx") or {}

    run_id, _, field = body.partition(".")

    # 1) mr：运行号存在，字段大小写修一下
    if ns == "mr" and run_id in mr and field:
        canonical = _match_name(field, mr[run_id])
        if canonical:
            return f"{run_id}.{canonical}"

    # 2) fact：补 FACT- 前缀 / 大小写
    for candidate in (body, f"FACT-{body}"):
        canonical = _match_name(candidate, facts)
        if canonical:
            return canonical

    # 3) case：补 CASE- 前缀 / 大小写，字段可选
    for candidate in (body, f"CASE-{body}"):
        cid, _, case_field = candidate.partition(".")
        canonical_id = _match_name(cid, cases.keys())
        if not canonical_id:
            continue
        if not case_field:
            return canonical_id
        canonical_field = _match_name(case_field, cases[canonical_id])
        if canonical_field:
            return f"{canonical_id}.{canonical_field}"

    # 4) ctx：事件 id 大小写
    for candidate in (body,):
        ev_id, _, ev_field = candidate.partition(".")
        canonical_id = _match_name(ev_id, ctx.keys())
        if canonical_id:
            canonical_field = _match_name(ev_field, ctx[canonical_id]) if ev_field else ""
            return f"{canonical_id}.{canonical_field}" if canonical_field else canonical_id

    return None


def autofix_anchors(claims: list[dict], catalog: dict) -> list[str]:
    """就地修复 anchor_refs，返回修复记录（供核查留痕）。"""
    fixes: list[str] = []
    for claim in claims:
        refs = claim.get("anchor_refs") or []
        if not refs:
            continue
        fixed: list[str] = []
        for ref in refs:
            if anchor_valid_in_catalog(ref, catalog):
                fixed.append(ref)
                continue
            suggestion = suggest_anchor(ref, catalog)
            if suggestion and suggestion != ref:
                fixes.append(f"{claim.get('claim_id')}: {ref} → {suggestion}")
                fixed.append(suggestion)
            else:
                fixed.append(ref)
        claim["anchor_refs"] = fixed
    return fixes


def anchor_violations(claims: list[dict], catalog: dict) -> list[str]:
    """列出仍不可解析的锚点（自动修复后仍存在的）。"""
    bad: list[str] = []
    for claim in claims:
        for ref in claim.get("anchor_refs") or []:
            if not anchor_valid_in_catalog(ref, catalog):
                bad.append(f"{claim.get('claim_id')}: 锚点不存在 {ref}")
    return bad
