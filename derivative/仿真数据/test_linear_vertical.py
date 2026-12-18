"""One-company forward bridge from the matrix term into deterministic DCF."""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from all_products import _matrix, build_scenario
from linear_vertical import run_basis_swap_vertical, run_forward_vertical, run_index_swap_vertical, run_swap_vertical
from simulate import _digest

ORACLE = json.loads((HERE / "单企业远期独立答案.json").read_text(encoding="utf-8"))


def _fixture(structure="FORWARD"):
    product = next(p for p in _matrix()["products"]
                   if p["product_code"] == "COMMODITY_LINEAR")
    return build_scenario(product, structure)


class LinearVerticalTests(unittest.TestCase):
    def test_forward_term_and_company_scenarios_match_hand_oracle(self):
        result = run_forward_vertical(_fixture())
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
        self.assertEqual(result["residual_tonnes"], 40)
        self.assertEqual(result["credit_charge_cny"], ORACLE["credit_charge_cny"])
        self.assertEqual(result["fee_cny"], ORACLE["fee_cny"])
        self.assertEqual(result["theoretical_present_value_cny"], 0)
        for name, expected in ORACLE["scenarios"].items():
            with self.subTest(name=name):
                self.assertEqual(result["scenarios"][name]["baseline_cny"],
                                 expected["baseline_cny"])
                self.assertEqual(result["scenarios"][name]["adopted_cny"],
                                 expected["adopted_cny"])

    def test_missing_credit_cost_stops_forward(self):
        fixture = _fixture()
        term = fixture["input_bundle"]["terms_catalog"][0]
        term["fields"]["credit_charge_per_tonne"]["value"] = None
        term["fields"]["credit_charge_per_tonne"]["field_status"] = "UNKNOWN"
        raw = fixture["input_bundle"]
        raw["input_hash"] = _digest(raw)
        fixture["scenario_set"]["base_input_hash"] = raw["input_hash"]
        fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])
        self.assertEqual(run_forward_vertical(fixture)["status"], "INPUT_REJECTED")

    def test_two_period_fixed_float_swap_preserves_time_mismatch(self):
        oracle = json.loads((HERE / "单企业固定浮动互换独立答案.json").read_text(encoding="utf-8"))
        result = run_swap_vertical(_fixture("FIXED_FLOATING_SWAP"))
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
        self.assertEqual(result["period_quantities_tonnes"], [20, 20])
        self.assertEqual(result["theoretical_present_value_cny"], 0)
        self.assertEqual(result["credit_charge_cny"], oracle["credit_charge_cny"])
        self.assertEqual(result["fee_cny"], oracle["fee_cny"])
        for name, expected in oracle["scenarios"].items():
            for key, value in expected.items():
                self.assertEqual(result["scenarios"][name][key], value)

    def test_swap_missing_counterparty_stops_calculation(self):
        fixture = _fixture("FIXED_FLOATING_SWAP")
        fixture["input_bundle"]["contracting_contexts"][0]["counterparty_id"] = None
        raw = fixture["input_bundle"]
        raw["input_hash"] = _digest(raw)
        fixture["scenario_set"]["base_input_hash"] = raw["input_hash"]
        fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])
        self.assertEqual(run_swap_vertical(fixture)["status"], "INPUT_REJECTED")

    def test_basis_swap_uses_independent_two_period_basis_path(self):
        oracle = json.loads((HERE / "单企业基差互换独立答案.json").read_text(encoding="utf-8"))
        result = run_basis_swap_vertical(_fixture("BASIS_SWAP"))
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
        self.assertEqual(result["theoretical_present_value_cny"], 0)
        for name, expected in oracle["scenarios"].items():
            for key, value in expected.items():
                self.assertEqual(result["scenarios"][name][key], value)

    def test_index_swap_uses_weighted_component_paths(self):
        oracle = json.loads((HERE / "单企业指数互换独立答案.json").read_text(encoding="utf-8"))
        result = run_index_swap_vertical(_fixture("INDEX_SWAP"))
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
        self.assertEqual(result["index_weights"], [0.6, 0.4])
        self.assertEqual(result["theoretical_present_value_cny"], 0)
        for name, expected in oracle["scenarios"].items():
            for key, value in expected.items():
                self.assertEqual(result["scenarios"][name][key], value)

    def test_swap_period_notional_dates_must_match_fixing_schedule(self):
        fixture = _fixture("FIXED_FLOATING_SWAP")
        row = fixture["input_bundle"]["terms_catalog"][0]["fields"]["notional_schedule"]["value"]["rows"][0]
        row["period_end"] = "2030-05-01"
        raw = fixture["input_bundle"]
        raw["input_hash"] = _digest(raw)
        fixture["scenario_set"]["base_input_hash"] = raw["input_hash"]
        fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])
        self.assertEqual(run_swap_vertical(fixture)["status"], "INPUT_REJECTED")


if __name__ == "__main__":
    unittest.main()
