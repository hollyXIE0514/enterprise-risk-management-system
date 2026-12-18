"""Frozen invented batch-seven paths; no observed prices or company records."""

from __future__ import annotations


def _case(structure, spot, **terms):
    return {
        "manifest": {
            "classification": "SYNTHETIC_TEST_ONLY",
            "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
            "base_fixture_ref": "单企业业务基线.json",
            "generation_id": "SYN_COMPLETE_GENERATION_001",
            "product_code": ("QUANTITY_OR_TERMINATION_OPTION" if structure in
                             {"ACCUMULATOR", "DEACCUMULATOR", "TARGET_REDEMPTION"}
                             else "OPERATIONAL_OPTIONALITY"),
            "structure": structure,
            "permission": "TEST_ONLY_NO_ENTERPRISE_INFERENCE",
            "model_catalog_status": "PLANNED",
        },
        "market": {
            "source_classification": "SYNTHETIC_MARKET",
            "spot": spot,
            "discount_factors": [1, 0.9, 0.8],
            "currency": "CNY",
            "price_unit": "CNY/tonne",
        },
        "terms": {
            "source_classification": "SYNTHETIC_CONTRACT",
            "required_marker": "EXPLICIT_TERMS_V1",
            "quantity_unit": "tonne",
            "periods": ["P1", "P2", "P3"],
            **terms,
        },
    }


CASES = {
    "ACCUMULATOR": _case("ACCUMULATOR", [9, 12, 16], strike=10,
        base_quantity=2, adverse_multiplier=2, knockout_level=15,
        target_gain=None, prior_gain=0, prior_quantity=0,
        prior_terminated=False, event_order="KNOCKOUT_QUANTITY_TARGET"),
    "DEACCUMULATOR": _case("DEACCUMULATOR", [11, 8, 4], strike=10,
        base_quantity=2, adverse_multiplier=2, knockout_level=5,
        target_gain=None, prior_gain=0, prior_quantity=0,
        prior_terminated=False, event_order="KNOCKOUT_QUANTITY_TARGET"),
    "TARGET_REDEMPTION": _case("TARGET_REDEMPTION", [9, 14, 20], strike=10,
        base_quantity=2, adverse_multiplier=2, knockout_level=None,
        target_gain=6, prior_gain=1, prior_quantity=0,
        prior_terminated=False, event_order="KNOCKOUT_QUANTITY_TARGET"),
    "SWING": _case("SWING", [8, 12, 15], strike=10,
        nomination=[1, 0, 2], period_min=[0, 0, 0],
        period_max=[2, 2, 2], total_min=3, total_max=4,
        prior_used=0, nomination_locked=True),
    "FLEXIBLE_DELIVERY": _case("FLEXIBLE_DELIVERY", [8, 12, 15], strike=10,
        nomination=[1, 2, 1], period_min=[0, 0, 0],
        period_max=[2, 2, 2], terminal_quantity=4,
        initial_inventory=4, nomination_locked=True),
    "STORAGE": _case("STORAGE", [8, 12, 15], nomination=[2, -1, -1],
        initial_inventory=0, terminal_inventory=0, capacity=2,
        injection_limit=2, withdrawal_limit=1, fee_per_unit=1,
        loss_per_period=0, nomination_locked=True),
    "TOLLING": _case("TOLLING", [8, 12, 15], nomination=[1, 0, 2],
        output_price=[20, 25, 30], output_yield=0.8,
        input_per_unit=1, variable_cost=2, capacity=[2, 2, 2],
        initial_input_inventory=3, terminal_input_inventory=0,
        nomination_locked=True),
}
