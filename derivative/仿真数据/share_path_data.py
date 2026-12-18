"""Build test-only sidecars for the 17 unconnected path structures.

The sidecars link to all_products.build_scenario by input hash. They do not
change its input bundle, create a ModelRun, or supply an option price.
"""

from __future__ import annotations

import json
from pathlib import Path

from all_products import _matrix, build_scenario
from path_family_fixture import MATRIX_SHAPES, TERMS
from share_path_oracle import ORACLE_CASHFLOWS_CNY

HERE = Path(__file__).resolve().parent
SCENARIO_IDS = ("BASE", "UP", "DOWN", "EDGE_TRIGGER")
PRICE_KEYS = frozenset({
    "strike", "barrier", "lower_barrier", "upper_barrier", "base_strike",
    "ladder_level", "locked_payoff", "triggered_payment", "cash_payout",
    "lower", "upper", "coupon_per_observation", "original_strike",
    "inner_strike", "outer_strike", "rebate_at_expiry",
})
NEGATIVE_FIELD = {
    "FIXED_STRIKE_AVERAGE": "fixing_weights",
    "FLOATING_STRIKE_AVERAGE": "fixing_indices",
    "SINGLE_BARRIER": "barrier_kind",
    "DOUBLE_BARRIER": "lower_barrier",
    "KNOCK_IN": "monitoring_indices",
    "KNOCK_OUT": "rebate_at_expiry",
    "FIXED_STRIKE_LOOKBACK": "observation_indices",
    "FLOATING_STRIKE_LOOKBACK": "observation_indices",
    "FUTURE_STRIKE_FIXING": "strike_fixing_index",
    "TERM_DEFINED_LADDER": "ladder_level",
    "TERM_DEFINED_COMMODITY_SHARK_FIN": "participation_rate",
    "DIGITAL": "cash_payout",
    "RANGE": "lower",
    "CORRIDOR": "coupon_per_observation",
    "RESET": "reset_rule",
    "CHOOSER": "choice_rule",
    "COMPOUND": "decision_rule",
}


def _scaled_terms(structure: str) -> dict:
    definition = {}
    for name, value in TERMS[structure].items():
        definition[name] = (value * 1000 if name in PRICE_KEYS else
                            list(value) if isinstance(value, tuple) else value)
    return definition


def build_records() -> dict[str, tuple[dict, dict]]:
    """Return input sidecars and independent literal answers by structure."""
    products = {p["product_code"]: p for p in _matrix()["products"]}
    if set(ORACLE_CASHFLOWS_CNY) != {
        f"{code}__{structure}" for code, structures in MATRIX_SHAPES.items()
        for structure in structures
    }:
        raise ValueError("literal oracle does not cover the 17 path structures")
    records = {}
    for code, structures in MATRIX_SHAPES.items():
        for structure in structures:
            key = f"{code}__{structure}"
            base = build_scenario(products[code], structure)
            bundle = base["input_bundle"]
            scenario_set = base["scenario_set"]
            scenarios = {s["scenario_id"]: s for s in scenario_set["scenarios"]}
            if set(scenarios) != {"BASE", "UP", "DOWN"}:
                raise ValueError(f"{key}: shared scenario set changed")
            paths = {}
            for sid in SCENARIO_IDS[:3]:
                scenario = scenarios[sid]
                first = scenario["exercise_price_path"][0]["future_cny_per_tonne"]
                paths[sid] = {
                    "path_cny_per_tonne": [int(first), *scenario["future_path_cny_per_tonne"]],
                    "scenario_kind": scenario["kind"],
                    "source": "enterprise_case.build_enterprise_case frozen scenario_set",
                }
            edge_path = {
                "path_cny_per_tonne": [100000, 120000, 110000],
                "scenario_kind": "ADDITIONAL_SYNTHETIC_EVENT_BRANCH",
                "source": "share_path_data.py explicit boundary test vector",
            }
            common = {
                "classification": "SYNTHETIC_TEST_ONLY",
                "company_id": bundle["company_id"],
                "generation_id": bundle["generation_id"],
                "product_code": code,
                "structure": structure,
                "base_input_hash": bundle["input_hash"],
                "scenario_set_id": scenario_set["scenario_set_id"],
            }
            if common["company_id"] != "HUNAN_YUNENG_SYNTHETIC_TEST_CASE":
                raise ValueError(f"{key}: simulated company identity changed")
            definition = _scaled_terms(structure)
            missing_field = NEGATIVE_FIELD[structure]
            negative_id = f"MISSING_{missing_field.upper()}"
            supplement = {
                **common,
                "artifact_role": "STRUCTURE_SPECIFIC_SUPPLEMENT_TO_ALL_PRODUCTS_SCENARIO",
                "base_scenario_ref": f"全产品输入/{key}.json",
                "base_generator": "all_products.build_scenario",
                "base_fixture_ref": "单企业业务基线.json",
                "composition_rule": (
                    "Use base scenario for identity and business context; this sidecar "
                    "supplies structure-specific path terms and branch vectors. "
                    "No production runtime term mapping is asserted."
                ),
                "route_status": "PLANNED",
                "real_company_or_market_data_used": False,
                "source_and_permission": {
                    "source_class": "SYNTHETIC_CONTRACT_AND_SCENARIO",
                    "source_version": "share-path-data-v1",
                    "internal_calculation": "TEST_ONLY",
                    "external_quote_or_enterprise_fact": False,
                },
                "term_definition": {
                    "quantity_tonnes": 40,
                    "currency": "CNY",
                    "price_unit": "CNY/tonne",
                    "underlying_ref": "SYN_FUTURE_PRICE",
                    "right_and_state_terms": definition,
                    "fixing_dates": ["2030-04-01", "2030-07-01"],
                    "payment_dates": ["2030-04-02", "2030-07-02"],
                    "missing_fixing_rule": "SUSPEND_VALUATION",
                    "event_order": ["FIXING", "STATE_UPDATE", "PAYOFF", "SETTLEMENT"],
                },
                "events": [
                    {"event_id": "EVENT_FIXING", "at": "2030-04-01T16:00:00+08:00",
                     "depends_on": [], "source_ref": "SYN_FUTURE_PRICE"},
                    {"event_id": "STATE_UPDATE", "at": "2030-04-01T16:00:00+08:00",
                     "depends_on": ["EVENT_FIXING"], "rule_ref": "term_definition.right_and_state_terms"},
                    {"event_id": "EVENT_PAYMENT", "at": "2030-04-02",
                     "depends_on": ["STATE_UPDATE"],
                     "rule": ("COMPOUND_OUTER_STRIKE_IF_EXERCISED_ELSE_ZERO"
                              if structure == "COMPOUND" else "NO_INTERIM_PAYMENT")},
                    {"event_id": "EXPIRY_FIXING", "at": "2030-07-01T16:00:00+08:00",
                     "depends_on": ["STATE_UPDATE"], "source_ref": "SYN_FUTURE_PRICE"},
                    {"event_id": "EXPIRY_PAYOFF", "at": "2030-07-01T16:00:00+08:00",
                     "depends_on": ["EXPIRY_FIXING", "STATE_UPDATE"],
                     "rule_ref": "term_definition.right_and_state_terms"},
                    {"event_id": "EXPIRY_PAYMENT", "at": "2030-07-02",
                     "depends_on": ["EXPIRY_PAYOFF"]},
                ],
                "model_inputs": {
                    "scenario_method": "DETERMINISTIC_FROZEN_PATH_CASHFLOW",
                    "volatility_assumption": "NOT_USED_FOR_SCENARIO_CASHFLOW",
                    "calibrated_model_parameters": None,
                    "valuation_benchmark": "NOT_PROVIDED",
                },
                "frozen_paths": paths,
                "additional_test_paths": {"EDGE_TRIGGER": edge_path},
                "positive_cases": [
                    {"case_id": sid, "path_ref": sid, "expected_status": "SCENARIO_CASHFLOW_ONLY"}
                    for sid in SCENARIO_IDS
                ],
                "negative_cases": [
                    {"case_id": negative_id,
                     "mutation": {f"term_definition.right_and_state_terms.{missing_field}": None},
                     "expected_status": "INPUT_REJECTED",
                     "expected_stop": "STRUCTURE_TERM_INCOMPLETE"},
                    {"case_id": "GENERATION_MISMATCH",
                     "mutation": {"generation_id": "SYN_STALE_GENERATION"},
                     "expected_status": "INPUT_REJECTED",
                     "expected_stop": "GENERATION_MISMATCH"},
                ],
                "limitations": [
                    "Sidecar data are synthetic, not an accepted RiskCase input or enterprise trade.",
                    "Path cashflows do not include premium, fees, funding, hedge effect, or enterprise P&L.",
                    "No calibrated option valuation or independent market price is supplied.",
                ],
            }
            rows = {}
            for sid, amounts in zip(SCENARIO_IDS, ORACLE_CASHFLOWS_CNY[key]):
                rows[sid] = [
                    {"payment_date": "2030-04-02", "amount_cny": amounts[0]},
                    {"payment_date": "2030-07-02", "amount_cny": amounts[1]},
                ]
            expected = {
                **common,
                "artifact_role": "INDEPENDENT_LITERAL_SCENARIO_CASHFLOW_ORACLE",
                "oracle_source": "share_path_oracle.py manually derived literals",
                "quantity_tonnes": 40,
                "scenario_cashflows_cny": rows,
                "negative_case_expected_status": {
                    negative_id: "INPUT_REJECTED",
                    "GENERATION_MISMATCH": "INPUT_REJECTED",
                },
                "valuation_status": "NOT_PROVIDED",
                "valuation_benchmark": None,
                "valuation_reason": "No independently validated model or calibrated market price for this structure.",
                "cashflow_scope": "undiscounted contract payoff on frozen synthetic paths only",
            }
            records[key] = (supplement, expected)
    return records


def write_records() -> int:
    records = build_records()
    input_dir = HERE / "共享补充数据"
    answer_dir = HERE / "共享预期答案"
    input_dir.mkdir(exist_ok=True)
    answer_dir.mkdir(exist_ok=True)
    for key, (supplement, expected) in records.items():
        for directory, data in ((input_dir, supplement), (answer_dir, expected)):
            (directory / f"{key}.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(records)


if __name__ == "__main__":
    print(f"wrote {write_records()} synthetic path structure pairs")
