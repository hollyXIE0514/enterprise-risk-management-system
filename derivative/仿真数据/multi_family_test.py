"""Batch-six independent literal cash and valuation oracles."""

import unittest

from multi_family_fixture import build_cases, broken_case
from multi_family_runner import run_case


# Two equally weighted joint paths, ten units, 0.9 discount factor.
# These values were hand-calculated from the declared path terminal prices.
ORACLE = {
    "MULTI_UNDERLYING_OPTION__COMMODITY_SPREAD": ((50, 0), 22.5),
    "MULTI_UNDERLYING_OPTION__CALENDAR_SPREAD": ((0, 200), 90.0),
    "MULTI_UNDERLYING_OPTION__BASKET": ((180, 0), 81.0),
    "MULTI_UNDERLYING_OPTION__BEST_OF": ((200, 50), 112.5),
    "MULTI_UNDERLYING_OPTION__WORST_OF": ((150, 0), 67.5),
}


class MultiFamilyTests(unittest.TestCase):
    def test_all_five_structures_match_independent_oracles(self):
        cases = build_cases()
        self.assertEqual(set(cases), set(ORACLE))
        for case_id, (cash, pv) in ORACLE.items():
            with self.subTest(case_id=case_id):
                result = run_case(cases[case_id])
                self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
                self.assertEqual(tuple(result["path_cashflows"].values()), cash)
                self.assertEqual(result["present_value"], pv)
                self.assertEqual(result["classification"], "SYNTHETIC_TEST_ONLY")

    def test_all_cases_bind_synthetic_baseline_and_synchronized_curves(self):
        for case in build_cases().values():
            with self.subTest(case_id=case["manifest"]["case_id"]):
                self.assertEqual(case["manifest"]["company_id"],
                                 "HUNAN_YUNENG_SYNTHETIC_TEST_CASE")
                self.assertEqual(case["manifest"]["base_fixture_ref"],
                                 "单企业业务基线.json")
                self.assertEqual(case["manifest"]["generation_id"],
                                 "SYN_COMPLETE_GENERATION_001")
                self.assertEqual(case["market"]["generation_id"],
                                 "SYN_COMPLETE_GENERATION_001")
                self.assertEqual(len(case["market"]["forward_curves"]), 2)
                self.assertEqual(len(case["market"]["joint_paths"]), 2)
                self.assertEqual(run_case(case)["status"], "TEST_ONLY_CALCULATED")

    def test_each_structure_rejects_a_negative_variant(self):
        for case in build_cases().values():
            with self.subTest(case_id=case["manifest"]["case_id"]):
                result = run_case(broken_case(case))
                self.assertEqual(result["status"], "INPUT_REJECTED", result)
                self.assertTrue(result["issues"])

    def test_joint_path_and_curve_gates_fail_closed(self):
        case = build_cases()["MULTI_UNDERLYING_OPTION__COMMODITY_SPREAD"]
        for defect in ("missing_path", "desynchronized_curve", "missing_basis",
                       "wrong_unit", "bad_probability", "wrong_ref",
                       "missing_discount", "wrong_generation"):
            with self.subTest(defect=defect):
                self.assertEqual(run_case(broken_case(case, defect))["status"],
                                 "INPUT_REJECTED")

    def test_source_and_calculation_permission_are_required(self):
        case = build_cases()["MULTI_UNDERLYING_OPTION__BASKET"]
        for defect in ("missing_source", "permission_denied", "wrong_baseline"):
            with self.subTest(defect=defect):
                self.assertEqual(run_case(broken_case(case, defect))["status"],
                                 "INPUT_REJECTED")


if __name__ == "__main__":
    unittest.main()
