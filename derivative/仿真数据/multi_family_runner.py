"""Isolated synthetic multi-underlying calculation; no production adapter."""

from __future__ import annotations

import math
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.derivative.pricing_multi import BasketPayoff, BestWorstPayoff, SpreadPayoff


def _finite(value: object, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("finite numeric market input required")
    number = float(value)
    if not math.isfinite(number) or (positive and number <= 0):
        raise ValueError("market input outside finite positive domain")
    return number


def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("timezone required for synchronized market inputs")
    return parsed


def run_case(case: dict) -> dict:
    try:
        manifest, terms, market = case["manifest"], case["terms"], case["market"]
        if (manifest["classification"] != "SYNTHETIC_TEST_ONLY" or
                manifest["real_company_or_market_data_used"] is not False or
                market["generation_id"] != manifest["generation_id"]):
            raise ValueError("synthetic provenance or generation mismatch")
        if (manifest["company_id"] != "HUNAN_YUNENG_SYNTHETIC_TEST_CASE" or
                manifest["base_fixture_ref"] != "单企业业务基线.json" or
                manifest["generation_id"] != "SYN_COMPLETE_GENERATION_001" or
                manifest["source_ref"] != "SELF_GENERATED_TEST" or
                manifest["permission"]["retain"] != "ALLOWED" or
                manifest["permission"]["internal_calculation"] != "ALLOWED"):
            raise ValueError("synthetic baseline, source or permission mismatch")
        if (terms["product_code"] != "MULTI_UNDERLYING_OPTION" or
                manifest["case_id"] != terms["product_code"] + "__" + terms["structure"]):
            raise ValueError("multi-underlying structure identity mismatch")
        refs = terms["underlying_refs"]
        if len(refs) != 2 or len(set(refs)) != 2:
            raise ValueError("exactly two distinct underlyings required")
        as_of, fixing = _timestamp(market["as_of"]), _timestamp(terms["fixing_at"])
        if as_of >= fixing:
            raise ValueError("fixing must follow market as-of")
        curves = market["forward_curves"]
        basis_nodes = market["cross_commodity_basis"]
        if (len(curves) != 2 or len(basis_nodes) != 2 or
                {c["underlying_ref"] for c in curves} != set(refs) or
                {b["underlying_ref"] for b in basis_nodes} != set(refs)):
            raise ValueError("complete curve and basis per underlying required")
        curves_by_ref = {c["underlying_ref"]: c for c in curves}
        basis_by_ref = {b["underlying_ref"]: b for b in basis_nodes}
        for ref in refs:
            curve, basis = curves_by_ref[ref], basis_by_ref[ref]
            if (curve["snapshot_id"] != market["snapshot_id"] or
                    _timestamp(curve["as_of"]) != as_of or
                    _timestamp(curve["fixing_at"]) != fixing or
                    _timestamp(basis["fixing_at"]) != fixing or
                    curve["unit"] != terms["unit"] or basis["unit"] != terms["unit"]):
                raise ValueError("curve and basis contexts must be synchronized")
            _finite(curve["forward"], positive=True)
            _finite(basis["adjustment"])
        discount = _finite(market["discount_factor"], positive=True)
        quantity = _finite(terms["quantity"], positive=True)
        strike = _finite(terms["strike"])
        if terms["right"] not in ("CALL", "PUT"):
            raise ValueError("option right must be CALL or PUT")
        structure = terms["structure"]
        if structure in ("COMMODITY_SPREAD", "CALENDAR_SPREAD"):
            if (terms["payoff_kind"] != "SPREAD" or
                    {terms["long_ref"], terms["short_ref"]} != set(refs)):
                raise ValueError("spread direction must bind both underlyings")
            payoff = SpreadPayoff(refs.index(terms["long_ref"]),
                                  refs.index(terms["short_ref"]), strike,
                                  terms["right"], 1)
        elif structure == "BASKET":
            if terms["payoff_kind"] != "BASKET":
                raise ValueError("basket payoff kind mismatch")
            payoff = BasketPayoff(tuple(terms["weights"]), strike, terms["right"], 1)
        elif structure in ("BEST_OF", "WORST_OF"):
            if terms["payoff_kind"] != structure.removesuffix("_OF"):
                raise ValueError("selection payoff kind mismatch")
            payoff = BestWorstPayoff(terms["payoff_kind"], strike, terms["right"], 1)
        else:
            raise ValueError("unrecognized multi-underlying structure")
        paths = market["joint_paths"]
        if not paths or len({p["path_id"] for p in paths}) != len(paths):
            raise ValueError("explicit distinct joint paths required")
        if not math.isclose(math.fsum(_finite(p["probability"], positive=True)
                                       for p in paths), 1.0, abs_tol=1e-12):
            raise ValueError("joint path probabilities must total one")
        cashflows = {}
        for path in paths:
            if (len(path["fixing_grid"]) != 2 or
                    [_timestamp(t) for t in path["fixing_grid"]] != [as_of, fixing] or
                    set(path["levels"]) != set(refs)):
                raise ValueError("joint path grid or underlying reference mismatch")
            levels = []
            for ref in refs:
                raw = path["levels"][ref]
                if len(raw) != 2 or not math.isclose(
                        _finite(raw[0], positive=True),
                        _finite(curves_by_ref[ref]["forward"], positive=True)):
                    raise ValueError("joint path must start at synchronized forward node")
                adjusted = [_finite(level, positive=True) +
                            _finite(basis_by_ref[ref]["adjustment"]) for level in raw]
                if min(adjusted) <= 0:
                    raise ValueError("basis-adjusted level must be positive")
                levels.append(adjusted)
            cashflows[path["path_id"]] = quantity * payoff(levels)
        expected_cash = math.fsum(p["probability"] * cashflows[p["path_id"]]
                                  for p in paths)
        return {"status": "TEST_ONLY_CALCULATED", "classification": "SYNTHETIC_TEST_ONLY",
                "case_id": manifest["case_id"], "snapshot_id": market["snapshot_id"],
                "path_cashflows": cashflows, "undiscounted_expected_cash": expected_cash,
                "present_value": discount * expected_cash,
                "limit": "isolated synthetic joint-path valuation; production route remains PLANNED"}
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        return {"status": "INPUT_REJECTED", "classification": "SYNTHETIC_TEST_ONLY",
                "issues": [str(exc)]}
