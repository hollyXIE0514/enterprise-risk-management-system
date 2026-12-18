"""Independent, hand-entered cashflow oracle for five synthetic linear cases."""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from linear_family_runner import run_linear_family


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


class LinearFamilyTests(unittest.TestCase):
    def test_same_enterprise_baseline(self):
        manifest = read("linear_family_cases.json")["manifest"]
        self.assertEqual(manifest["company_id"], "HUNAN_YUNENG_SYNTHETIC_TEST_CASE")
        self.assertEqual(manifest["base_fixture_ref"], "单企业业务基线.json")
        self.assertEqual(manifest["generation_id"], "SYN_COMPLETE_GENERATION_001")

    def test_five_structures_have_independent_period_and_scenario_cashflows(self):
        result = run_linear_family(read("linear_family_cases.json"))
        oracle = read("linear_family_expected.json")
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED")
        self.assertEqual(set(result["structures"]), set(oracle["structures"]))
        for structure, scenarios in oracle["structures"].items():
            for scenario, expected in scenarios.items():
                with self.subTest(structure=structure, scenario=scenario):
                    actual = result["structures"][structure][scenario]
                    self.assertEqual(actual["cashflows"], expected["cashflows"])
                    self.assertAlmostEqual(actual["gross_pv"], expected["gross_pv"], places=6)
                    self.assertAlmostEqual(actual["cost_pv"], expected["cost_pv"], places=6)
                    self.assertAlmostEqual(actual["net_pv"], expected["net_pv"], places=6)

    def test_missing_fixing_rejects_affected_structure(self):
        cases = read("linear_family_cases.json")
        del cases["market_scenarios"]["UP"]["local_index"][1]
        result = run_linear_family(cases)
        self.assertEqual(result["status"], "INPUT_REJECTED")

    def test_unit_mismatch_rejects_before_calculation(self):
        cases = read("linear_family_cases.json")
        cases["terms"]["BASIS_SWAP"]["unit"] = "USD/barrel"
        self.assertEqual(run_linear_family(cases)["status"], "INPUT_REJECTED")

    def test_denied_calculation_permission_rejects(self):
        cases = read("linear_family_cases.json")
        cases["provenance"]["permission"]["internal_calculation"] = "DENIED"
        self.assertEqual(run_linear_family(cases)["status"], "INPUT_REJECTED")

    def test_unidentified_synthetic_source_rejects(self):
        cases = read("linear_family_cases.json")
        cases["provenance"]["source_id"] = ""
        self.assertEqual(run_linear_family(cases)["status"], "INPUT_REJECTED")

    def test_negative_credit_charge_rejects(self):
        cases = read("linear_family_cases.json")
        cases["terms"]["INDEX_SWAP"]["credit_charge_per_tonne"] = -1
        self.assertEqual(run_linear_family(cases)["status"], "INPUT_REJECTED")

    def test_old_generation_rejects(self):
        cases = read("linear_family_cases.json")
        cases["terms"]["FORWARD"]["generation_id"] = "OLD"
        self.assertEqual(run_linear_family(cases)["status"], "INPUT_REJECTED")

    def test_funding_spread_changes_only_futures_cost(self):
        cases = read("linear_family_cases.json")
        base = run_linear_family(cases)
        cases["terms"]["FUTURE"]["funding_spread"] = 0.16
        changed = run_linear_family(cases)
        self.assertAlmostEqual(changed["structures"]["FUTURE"]["BASE"]["net_pv"],
                               base["structures"]["FUTURE"]["BASE"]["net_pv"] - 9.78)
        self.assertEqual(changed["structures"]["FORWARD"], base["structures"]["FORWARD"])


if __name__ == "__main__":
    unittest.main()
