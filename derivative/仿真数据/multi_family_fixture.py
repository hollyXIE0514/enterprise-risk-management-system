"""Declared synthetic joint paths for the five batch-six structures."""

from __future__ import annotations

from copy import deepcopy

AS_OF = "2030-01-01T09:00:00+08:00"
FIXING = "2030-07-01T16:00:00+08:00"
SNAPSHOT = "SYN_MULTI_SNAPSHOT_V1"
UNIT = "CNY_PER_SYN_UNIT"
SHAPES = {
    "COMMODITY_SPREAD": {"refs": ("SYN_LITHIUM", "SYN_NICKEL"),
                         "starts": (100, 80), "ends": ((120, 110), (90, 100)),
                         "kind": "SPREAD", "strike": 0, "basis": (0, 5)},
    "CALENDAR_SPREAD": {"refs": ("SYN_LITHIUM_JUL", "SYN_LITHIUM_SEP"),
                        "starts": (100, 110), "ends": ((120, 100), (90, 120)),
                        "kind": "SPREAD", "strike": 10, "basis": (0, 0)},
    "BASKET": {"refs": ("SYN_LITHIUM", "SYN_NICKEL"),
               "starts": (100, 80), "ends": ((120, 110), (90, 100)),
               "kind": "BASKET", "strike": 100, "basis": (0, 5)},
    "BEST_OF": {"refs": ("SYN_LITHIUM", "SYN_NICKEL"),
                "starts": (100, 80), "ends": ((120, 110), (90, 100)),
                "kind": "BEST", "strike": 100, "basis": (0, 5)},
    "WORST_OF": {"refs": ("SYN_LITHIUM", "SYN_NICKEL"),
                 "starts": (100, 80), "ends": ((120, 110), (90, 100)),
                 "kind": "WORST", "strike": 100, "basis": (0, 5)},
}


def build_cases() -> dict[str, dict]:
    cases = {}
    for structure, shape in SHAPES.items():
        case_id = f"MULTI_UNDERLYING_OPTION__{structure}"
        refs = shape["refs"]
        cases[case_id] = {
            "manifest": {"classification": "SYNTHETIC_TEST_ONLY", "version": "multi-family-v1",
                         "case_id": case_id, "generation_id": "SYN_COMPLETE_GENERATION_001",
                         "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
                         "base_fixture_ref": "单企业业务基线.json",
                         "source_ref": "SELF_GENERATED_TEST",
                         "permission": {"retain": "ALLOWED", "internal_calculation": "ALLOWED"},
                         "real_company_or_market_data_used": False},
            "terms": {"product_code": "MULTI_UNDERLYING_OPTION", "structure": structure,
                      "underlying_refs": list(refs), "payoff_kind": shape["kind"],
                      "strike": shape["strike"], "right": "CALL",
                      "weights": [0.6, 0.4] if structure == "BASKET" else None,
                      "long_ref": refs[1] if structure == "CALENDAR_SPREAD" else refs[0],
                      "short_ref": refs[0] if structure == "CALENDAR_SPREAD" else refs[1],
                      "quantity": 10, "currency": "CNY", "unit": UNIT,
                      "fixing_at": FIXING},
            "market": {"snapshot_id": SNAPSHOT, "generation_id": "SYN_COMPLETE_GENERATION_001",
                       "as_of": AS_OF, "discount_factor": 0.9,
                       "forward_curves": [
                           {"underlying_ref": ref, "as_of": AS_OF,
                            "fixing_at": FIXING, "forward": start,
                            "snapshot_id": SNAPSHOT, "unit": UNIT}
                           for ref, start in zip(refs, shape["starts"])],
                       "cross_commodity_basis": [
                           {"underlying_ref": ref, "adjustment": basis,
                            "fixing_at": FIXING, "unit": UNIT}
                           for ref, basis in zip(refs, shape["basis"])],
                       "joint_paths": [
                           {"path_id": f"JOINT_{i}", "probability": 0.5,
                            "fixing_grid": [AS_OF, FIXING],
                            "levels": {ref: [start, end]
                                       for ref, start, end in zip(refs, shape["starts"], ends)}}
                           for i, ends in enumerate(shape["ends"], start=1)]},
        }
    return cases


def broken_case(case: dict, defect: str | None = None) -> dict:
    bad = deepcopy(case)
    if defect is None:
        defect = {
            "COMMODITY_SPREAD": "missing_basis", "CALENDAR_SPREAD": "desynchronized_curve",
            "BASKET": "bad_probability", "BEST_OF": "wrong_ref",
            "WORST_OF": "missing_path",
        }[case["terms"]["structure"]]
    market = bad["market"]
    if defect == "missing_path":
        market["joint_paths"].pop()
    elif defect == "desynchronized_curve":
        market["forward_curves"][1]["as_of"] = "2030-01-01T08:59:00+08:00"
    elif defect == "missing_basis":
        market["cross_commodity_basis"].pop()
    elif defect == "wrong_unit":
        market["forward_curves"][1]["unit"] = "USD_PER_SYN_UNIT"
    elif defect == "bad_probability":
        market["joint_paths"][0]["probability"] = 0.8
    elif defect == "wrong_ref":
        market["joint_paths"][0]["levels"].pop(bad["terms"]["underlying_refs"][1])
    elif defect == "missing_discount":
        del market["discount_factor"]
    elif defect == "wrong_generation":
        market["generation_id"] = "SYN_OLD_GENERATION"
    elif defect == "missing_source":
        del bad["manifest"]["source_ref"]
    elif defect == "permission_denied":
        bad["manifest"]["permission"]["internal_calculation"] = "DENIED"
    elif defect == "wrong_baseline":
        bad["manifest"]["base_fixture_ref"] = "UNRELATED_BASELINE.json"
    else:
        raise ValueError("unknown synthetic defect")
    bad["manifest"]["variant"] = defect
    return bad
