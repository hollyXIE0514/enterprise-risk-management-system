"""rules/n0_rules.py：入口层规则（N0 结构/版本/代次/状态/波动率）。"""

from __future__ import annotations

from ..contracts.logical import Severity
from .engine import RuleResult, register


@register("V01_bundle_id_unique")
def v01_bundle_id_unique(ctx):
    case = ctx.get("case_bundle", {})
    deriv = ctx.get("derivative_bundle", {})
    cid = case.get("meta", {}).get("bundle_id")
    did = deriv.get("meta", {}).get("bundle_id")
    if not cid or not did or cid == did:
        return RuleResult("V01_bundle_id_unique", Severity.BLOCKING, False, "bundle_id 缺失或重复", "meta.bundle_id", cid, did)
    return RuleResult("V01_bundle_id_unique", Severity.BLOCKING, True)


@register("V08_schema_version")
def v08_schema_version(ctx):
    case = ctx.get("case_bundle", {})
    deriv = ctx.get("derivative_bundle", {})
    cv = case.get("meta", {}).get("schema_version")
    dv = deriv.get("meta", {}).get("schema_version")
    if cv != "3.0" or dv != "3.0":
        return RuleResult(
            "V08_schema_version", Severity.BLOCKING, False,
            "schema_version 非 3.0", "meta.schema_version", "3.0", f"case={cv} deriv={dv}",
        )
    return RuleResult("V08_schema_version", Severity.BLOCKING, True)


@register("V38_source_bundle_match")
def v38_source_bundle_match(ctx):
    case = ctx.get("case_bundle", {})
    deriv = ctx.get("derivative_bundle", {})
    src = deriv.get("meta", {}).get("source_case_bundle_id")
    cb = case.get("meta", {}).get("bundle_id")
    if src and src != cb:
        return RuleResult(
            "V38_source_bundle_match", Severity.BLOCKING, False,
            "代次/源包不一致", "meta.source_case_bundle_id", cb, src,
        )
    return RuleResult("V38_source_bundle_match", Severity.BLOCKING, True)


@register("V40_validation_status")
def v40_validation_status(ctx):
    for name, b in (("case", ctx.get("case_bundle", {})), ("deriv", ctx.get("derivative_bundle", {}))):
        st = b.get("meta", {}).get("validation_status")
        if st != "PASSED":
            return RuleResult(
                "V40_validation_status", Severity.BLOCKING, False,
                f"{name} 包非 PASSED", "meta.validation_status", "PASSED", st,
            )
    return RuleResult("V40_validation_status", Severity.BLOCKING, True)


@register("V04_required_external_purchase")
def v04_required_external_purchase(ctx):
    view = ctx.get("view")
    if view is None:
        return RuleResult("V04_required_external_purchase", Severity.BLOCKING, True)
    for p in view.risk_paths:
        if p.external_purchase_quantity is None:
            return RuleResult(
                "V04_required_external_purchase", Severity.BLOCKING, False,
                "缺 external_purchase_quantity", p.path_id, "必填", None,
            )
    return RuleResult("V04_required_external_purchase", Severity.BLOCKING, True)


@register("V17_vol_range")
def v17_vol_range(ctx):
    view = ctx.get("view")
    if view is None or view.market_snapshot.implied_volatility is None:
        return RuleResult("V17_vol_range", Severity.BLOCKING, True)
    iv = view.market_snapshot.implied_volatility.value
    if not (0 <= iv <= 2):  # 0~200%
        return RuleResult(
            "V17_vol_range", Severity.BLOCKING, False,
            "隐含波动率越界", "market_snapshot.implied_volatility", "0~2", iv,
        )
    return RuleResult("V17_vol_range", Severity.BLOCKING, True)
