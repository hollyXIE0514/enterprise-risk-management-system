"""Fixed synthetic leg terms and market slices for batch-four structures."""

from __future__ import annotations

from copy import deepcopy

AS_OF = "2030-01-01T09:00:00+08:00"
EXPIRY = "2030-07-01"
SETTLEMENT = "2030-07-02"
UNDERLYING = "SYN_LITHIUM_FUTURE_JUL2030"
SNAPSHOT = "SYN_COMBO_SNAPSHOT_V1"

# Each tuple is (right, strike, side, quantity). All other terms remain explicit
# on each generated leg, and every leg receives its own quote and vol node.
SHAPES = {
    "STRADDLE__CALL_AND_PUT_SAME_STRIKE": (("CALL", 100, "LONG", 1), ("PUT", 100, "LONG", 1)),
    "STRANGLE__CALL_AND_PUT_DIFFERENT_STRIKES": (("PUT", 90, "LONG", 1), ("CALL", 110, "LONG", 1)),
    "STRIP__TERM_DEFINED_PUT_HEAVY_COMBINATION": (("PUT", 100, "LONG", 2), ("CALL", 100, "LONG", 1)),
    "STRAP__TERM_DEFINED_CALL_HEAVY_COMBINATION": (("PUT", 100, "LONG", 1), ("CALL", 100, "LONG", 2)),
    "BUTTERFLY_SPREAD__CALL_BUTTERFLY": (("CALL", 90, "LONG", 1), ("CALL", 100, "SHORT", 2), ("CALL", 110, "LONG", 1)),
    "BUTTERFLY_SPREAD__PUT_BUTTERFLY": (("PUT", 90, "LONG", 1), ("PUT", 100, "SHORT", 2), ("PUT", 110, "LONG", 1)),
    "BUTTERFLY_SPREAD__OTHER_VERIFIED_LEG_FORM": (("CALL", 90, "SHORT", 1), ("CALL", 100, "LONG", 2), ("CALL", 110, "SHORT", 1)),
    "BULL_SPREAD__BULL_CALL": (("CALL", 90, "LONG", 1), ("CALL", 110, "SHORT", 1)),
    "BULL_SPREAD__BULL_PUT": (("PUT", 90, "LONG", 1), ("PUT", 110, "SHORT", 1)),
    "BULL_SPREAD__OTHER_VERIFIED_LEG_FORM": (("CALL", 90, "LONG", 1), ("CALL", 100, "SHORT", 1)),
    "BEAR_SPREAD__BEAR_CALL": (("CALL", 90, "SHORT", 1), ("CALL", 110, "LONG", 1)),
    "BEAR_SPREAD__BEAR_PUT": (("PUT", 90, "SHORT", 1), ("PUT", 110, "LONG", 1)),
    "BEAR_SPREAD__OTHER_VERIFIED_LEG_FORM": (("PUT", 100, "SHORT", 1), ("PUT", 110, "LONG", 1)),
}

# Independent synthetic executable bid/ask ladder, in CNY per underlying unit.
QUOTE_LADDER = {
    ("CALL", 90): (13, 14), ("CALL", 100): (7, 8), ("CALL", 110): (3, 4),
    ("PUT", 90): (3, 4), ("PUT", 100): (7, 8), ("PUT", 110): (13, 14),
}


def build_cases() -> dict[str, dict]:
    cases = {}
    for case_id, shape in SHAPES.items():
        legs = []
        quotes = []
        vols = []
        for index, (right, strike, side, quantity) in enumerate(shape, start=1):
            leg_id = f"{case_id}_L{index}"
            quote_id = f"{leg_id}_QUOTE"
            bid, ask = QUOTE_LADDER[(right, strike)]
            legs.append({"leg_id": leg_id, "right": right, "strike": strike,
                         "position_side": side, "quantity": quantity,
                         "contract_multiplier": 10, "underlying_ref": UNDERLYING,
                         "expiry_ref": EXPIRY, "settlement_ref": SETTLEMENT,
                         "currency": "CNY", "unit": "CNY_PER_SYN_UNIT",
                         "quote_id": quote_id})
            quotes.append({"quote_id": quote_id, "snapshot_id": SNAPSHOT,
                           "right": right, "strike": strike,
                           "underlying_ref": UNDERLYING, "expiry_ref": EXPIRY,
                           "currency": "CNY", "unit": "CNY_PER_SYN_UNIT",
                           "bid": bid, "ask": ask, "depth_units": 30,
                           "observed_at": AS_OF,
                           "executable_until": "2030-01-01T09:01:00+08:00"})
            vols.append({"quote_id": quote_id, "right": right,
                         "strike": strike, "volatility": 0.2})
        cases[case_id] = {
            "manifest": {"classification": "SYNTHETIC_TEST_ONLY",
                         "version": "combination-family-v1", "case_id": case_id,
                         "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
                         "base_fixture_ref": "单企业业务基线.json",
                         "generation_id": "SYN_COMPLETE_GENERATION_001",
                         "real_company_or_market_data_used": False},
            "terms": {"product_code": case_id.split("__")[0],
                      "structure": case_id.split("__", 1)[1],
                      "legs": legs},
            "market": {"snapshot_id": SNAPSHOT, "as_of": AS_OF,
                       "forward_curve": {"underlying_ref": UNDERLYING,
                                         "expiry_ref": EXPIRY, "forward": 100},
                       "discount_curve": {"settlement_ref": SETTLEMENT,
                                          "discount_factor": 0.95},
                       "time_to_expiry_years": 0.5,
                       "option_quotes": quotes, "vol_surface_nodes": vols},
            "expiry_scenarios": [80, 100, 120],
        }
    return cases


def broken_case(case: dict, defect: str | None = None) -> dict:
    """One declared negative variant per structure, or a requested defect."""
    bad = deepcopy(case)
    if defect is None:
        defects = ("missing_leg", "ratio", "mismatch_context", "stale", "depth",
                   "crossed", "missing_vol", "other_snapshot")
        defect = defects[list(SHAPES).index(case["manifest"]["case_id"]) % len(defects)]
    legs = bad["terms"]["legs"]
    market = bad["market"]
    if defect == "missing_leg":
        legs.pop()
    elif defect == "ratio":
        legs[0]["quantity"] = 3
    elif defect == "mismatch_context":
        legs[-1]["settlement_ref"] = "SYN_OTHER_SETTLEMENT"
    elif defect == "stale":
        market["option_quotes"][0]["executable_until"] = "2030-01-01T08:59:59+08:00"
    elif defect == "depth":
        market["option_quotes"][0]["depth_units"] = 1
    elif defect == "crossed":
        market["option_quotes"][0]["bid"] = 20
    elif defect == "missing_vol":
        market["vol_surface_nodes"].pop()
    elif defect == "other_snapshot":
        market["option_quotes"][0]["snapshot_id"] = "SYN_OLD_SNAPSHOT"
    else:
        raise ValueError("unknown synthetic defect")
    bad["manifest"]["variant"] = defect
    return bad
