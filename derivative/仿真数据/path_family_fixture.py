"""Versioned, hypothetical single-underlying terms for batch five.

No values here represent a company transaction or observed market quote.
"""

from __future__ import annotations

from copy import deepcopy

MATRIX_SHAPES = {
    "ASIAN_OPTION": ("FIXED_STRIKE_AVERAGE", "FLOATING_STRIKE_AVERAGE"),
    "BARRIER_OPTION": ("SINGLE_BARRIER", "DOUBLE_BARRIER", "KNOCK_IN", "KNOCK_OUT"),
    "LOOKBACK_OPTION": ("FIXED_STRIKE_LOOKBACK", "FLOATING_STRIKE_LOOKBACK"),
    "FORWARD_START_OPTION": ("FUTURE_STRIKE_FIXING",),
    "LADDER_OPTION": ("TERM_DEFINED_LADDER",),
    "SHARK_FIN_OPTION": ("TERM_DEFINED_COMMODITY_SHARK_FIN",),
    "OTHER_SINGLE_UNDERLYING_OPTION": ("DIGITAL", "RANGE", "CORRIDOR", "RESET", "CHOOSER", "COMPOUND"),
}

TERMS = {
    "FIXED_STRIKE_AVERAGE": {"right": "CALL", "strike": 100, "fixing_indices": (1, 2), "fixing_weights": (1, 1)},
    "FLOATING_STRIKE_AVERAGE": {"right": "CALL", "fixing_indices": (1, 2), "fixing_weights": (1, 1)},
    "SINGLE_BARRIER": {"right": "PUT", "strike": 100, "barrier_kind": "DOWN_IN", "barrier": 95, "inclusive": True, "rebate_at_expiry": 2, "monitoring_indices": (1, 2)},
    "DOUBLE_BARRIER": {"right": "PUT", "strike": 100, "barrier_kind": "DOUBLE_OUT", "lower_barrier": 85, "upper_barrier": 115, "inclusive": True, "rebate_at_expiry": 2, "monitoring_indices": (1, 2)},
    "KNOCK_IN": {"right": "CALL", "strike": 100, "barrier_kind": "UP_IN", "barrier": 115, "inclusive": True, "rebate_at_expiry": 2, "monitoring_indices": (1, 2)},
    "KNOCK_OUT": {"right": "CALL", "strike": 100, "barrier_kind": "UP_OUT", "barrier": 115, "inclusive": True, "rebate_at_expiry": 2, "monitoring_indices": (1, 2)},
    "FIXED_STRIKE_LOOKBACK": {"right": "CALL", "strike": 100, "observation_indices": (1, 2)},
    "FLOATING_STRIKE_LOOKBACK": {"right": "CALL", "observation_indices": (1, 2)},
    "FUTURE_STRIKE_FIXING": {"right": "CALL", "strike_ratio": 1, "strike_fixing_index": 1},
    "TERM_DEFINED_LADDER": {"right": "CALL", "base_strike": 100, "ladder_level": 115, "locked_payoff": 15, "inclusive": True, "observation_index": 1},
    "TERM_DEFINED_COMMODITY_SHARK_FIN": {"right": "CALL", "base_strike": 90, "participation_rate": .5, "barrier": 115, "inclusive": True, "triggered_payment": 3, "observation_index": 1},
    "DIGITAL": {"right": "CALL", "strike": 105, "cash_payout": 20, "inclusive": True, "observation_index": 1},
    "RANGE": {"lower": 100, "upper": 115, "cash_payout": 10, "inclusive": True, "observation_index": 1},
    "CORRIDOR": {"lower": 100, "upper": 115, "coupon_per_observation": 4, "inclusive": True, "observation_indices": (1, 2)},
    "RESET": {"right": "CALL", "original_strike": 100, "reset_rule": "MIN_ORIGINAL_AND_FIXING", "observation_index": 1},
    "CHOOSER": {"strike": 100, "choice_rule": "HIGHER_CONDITIONAL_FORWARD_INTRINSIC", "observation_index": 1},
    "COMPOUND": {"inner_right": "CALL", "inner_strike": 100, "outer_strike": 5, "decision_rule": "INNER_FORWARD_INTRINSIC_EXCEEDS_OUTER_STRIKE", "observation_index": 1},
}


def build_cases() -> dict[str, dict]:
    cases = {}
    for product, structures in MATRIX_SHAPES.items():
        for structure in structures:
            case_id = product + "__" + structure
            scenarios = {}
            for direction, path in (("high", (100, 120, 110)),
                                    ("low", (100, 90, 95))):
                for stage in ("before", "after"):
                    scenarios[f"{stage}_{direction}"] = {
                        "stage": stage,
                        "observed": path[:1] if stage == "before" else path[:2],
                        "projected": path[1:] if stage == "before" else path[2:],
                        "event_observed_at": None if stage == "before" else "2030-04-01T16:00:00+08:00",
                        "conditional_forward_at_event": path[2],
                    }
            cases[case_id] = {
                "manifest": {"classification": "SYNTHETIC_TEST_ONLY",
                             "version": "path-family-v1", "case_id": case_id,
                             "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
                             "base_fixture_ref": "单企业业务基线.json",
                             "generation": "SYN_COMPLETE_GENERATION_001",
                             "route_status": "PLANNED",
                             "real_company_or_market_data_used": False},
                "terms": {"product_code": product, "structure": structure,
                          "underlying_ref": "SYN_LITHIUM_FUTURE_JUL2030",
                          "currency": "CNY", "unit": "CNY_PER_SYN_UNIT",
                          "quantity": 10, "event_index": 1,
                          "event_at": "2030-04-01T16:00:00+08:00",
                          "expiry_at": "2030-07-01T16:00:00+08:00",
                          "definition": deepcopy(TERMS[structure])},
                "market": {"snapshot_id": "SYN_PATH_SNAPSHOT_V1",
                           "source_class": "SYNTHETIC_MARKET",
                           "discount_factors": (.95, .90),
                           "model": "DETERMINISTIC_SCENARIO_ZERO_VOL"},
                "scenarios": scenarios,
            }
    return cases


def broken_case(case: dict, defect: str = "definition") -> dict:
    bad = deepcopy(case)
    if defect == "definition":
        bad["terms"]["definition"].clear()
    elif defect == "source":
        bad["manifest"]["classification"] = "PUBLIC_COMPANY_FACT"
    else:
        raise ValueError("unknown synthetic defect")
    return bad
