"""Independent oracle checks for one enterprise futures vertical slice."""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from enterprise_case import build_enterprise_case
from futures_vertical import run_futures_vertical
from all_products import _matrix, build_scenario

ORACLE = json.loads((HERE / "单企业期货独立答案.json").read_text(encoding="utf-8"))


class FuturesVerticalTests(unittest.TestCase):
    def test_three_scenarios_match_independently_written_answers(self):
        result = run_futures_vertical(build_enterprise_case())
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED")
        self.assertEqual(result["residual_tonnes"],
                         ORACLE["residual_purchase_sensitivity_tonnes"])
        for name, expected in ORACLE["scenarios"].items():
            with self.subTest(name=name):
                actual = result["scenarios"][name]
                self.assertAlmostEqual(actual["baseline_cny"],
                                       expected["baseline_cny"])
                self.assertAlmostEqual(actual["adopted_cny"],
                                       expected["adopted_cny"])
                self.assertAlmostEqual(actual["future_cny_per_tonne"],
                                       expected["future_cny_per_tonne"])

    def test_wrong_case_identity_blocks_calculation(self):
        fixture = build_enterprise_case()
        fixture["risk_case_bundle"]["company_id"] = "OTHER_COMPANY"
        self.assertEqual(run_futures_vertical(fixture)["status"], "INPUT_REJECTED")

    def test_permission_denial_blocks_calculation(self):
        fixture = build_enterprise_case()
        fixture["input_bundle"]["permission_records"][0]["internal_calculation"] = "DENIED"
        self.assertEqual(run_futures_vertical(fixture)["status"], "INPUT_REJECTED")

    def test_modified_input_hash_blocks_calculation(self):
        fixture = build_enterprise_case()
        fixture["input_bundle"]["input_version"] = "2"
        self.assertEqual(run_futures_vertical(fixture)["status"], "INPUT_REJECTED")

    def test_frozen_scenario_tampering_blocks_calculation(self):
        fixture = build_enterprise_case()
        up = next(x for x in fixture["scenario_set"]["scenarios"]
                  if x["scenario_id"] == "UP")
        up["future_cny_per_tonne"] = 110000
        up["future_path_cny_per_tonne"][-1] = 110000
        result = run_futures_vertical(fixture)
        self.assertEqual(result["status"], "INPUT_REJECTED")

    def test_new_version_of_frozen_scenarios_drives_result(self):
        from simulate import _digest
        fixture = build_enterprise_case()
        scenarios = fixture["scenario_set"]
        up = next(x for x in scenarios["scenarios"] if x["scenario_id"] == "UP")
        up["future_cny_per_tonne"] = 110000
        up["future_path_cny_per_tonne"][-1] = 110000
        scenarios["scenario_set_id"] = "SYN_COMPANY_FUTURES_BASE_UP_DOWN_V2"
        scenarios["input_hash"] = _digest(scenarios)
        result = run_futures_vertical(fixture)
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED")
        self.assertEqual(result["scenarios"]["UP"]["baseline_cny"], -4400000)

    def test_scenario_generation_mismatch_blocks_calculation(self):
        fixture = build_enterprise_case()
        fixture["scenario_set"]["generation_id"] = "OLD_GENERATION"
        self.assertEqual(run_futures_vertical(fixture)["status"], "INPUT_REJECTED")

    def test_new_futures_quantity_must_match_assessed_residual(self):
        from simulate import _digest
        fixture = build_enterprise_case()
        term = next(t for t in fixture["input_bundle"]["terms_catalog"]
                    if t["term_id"] == "SYN_NEW_FUTURE_001")
        term["fields"]["notional_schedule"]["value"]["rows"][0]["quantity"] = 39
        fixture["input_bundle"]["input_hash"] = _digest(fixture["input_bundle"])
        fixture["scenario_set"]["base_input_hash"] = fixture["input_bundle"]["input_hash"]
        fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])
        result = run_futures_vertical(fixture)
        self.assertEqual(result["status"], "INPUT_REJECTED")
        self.assertIn("NEW_FUTURE_QUANTITY_MISMATCH", result["issues"])

    def test_private_test_ledger_must_reconcile_with_contract_and_market(self):
        fixture = build_enterprise_case()
        fixture["enterprise_test_ledger"]["new_future_fee_cny_per_lot"] = 6
        result = run_futures_vertical(fixture)
        self.assertEqual(result["status"], "INPUT_REJECTED")
        self.assertIn("TEST_LEDGER_MISMATCH", result["issues"])

    def test_scenario_period_path_must_end_at_declared_terminal_price(self):
        from simulate import _digest
        fixture = build_enterprise_case()
        path = fixture["scenario_set"]["scenarios"][0]["future_path_cny_per_tonne"]
        path[-1] = 101000
        fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])
        self.assertEqual(run_futures_vertical(fixture)["status"], "INPUT_REJECTED")

    def test_catalog_future_structure_reaches_same_enterprise_oracle(self):
        product = next(p for p in _matrix()["products"]
                       if p["product_code"] == "COMMODITY_LINEAR")
        fixture = build_scenario(product, "FUTURE")
        term_id = fixture["input_bundle"]["terms_catalog"][0]["term_id"]
        result = run_futures_vertical(fixture, candidate_term_id=term_id)
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
        self.assertEqual(result["candidate_term_id"], term_id)
        for name, expected in ORACLE["scenarios"].items():
            self.assertEqual(result["scenarios"][name]["adopted_cny"],
                             expected["adopted_cny"])


if __name__ == "__main__":
    unittest.main()
