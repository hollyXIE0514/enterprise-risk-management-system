"""Batch-five literal oracles for deterministic synthetic path scenarios."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from path_family_fixture import build_cases, broken_case
from path_family_runner import run_case


# Hand calculations per 10 units. High path is 100,120,110; low is
# 100,90,95. D1=.95 and D2=.90. These numbers never call the runner.
ORACLE = {
    "ASIAN_OPTION__FIXED_STRIKE_AVERAGE": ((0, 150, 135), (0, 0, 0)),
    "ASIAN_OPTION__FLOATING_STRIKE_AVERAGE": ((0, 0, 0), (0, 25, 22.5)),
    "BARRIER_OPTION__SINGLE_BARRIER": ((0, 20, 18), (0, 50, 45)),
    "BARRIER_OPTION__DOUBLE_BARRIER": ((0, 20, 18), (0, 50, 45)),
    "BARRIER_OPTION__KNOCK_IN": ((0, 100, 90), (0, 20, 18)),
    "BARRIER_OPTION__KNOCK_OUT": ((0, 20, 18), (0, 0, 0)),
    "LOOKBACK_OPTION__FIXED_STRIKE_LOOKBACK": ((0, 200, 180), (0, 0, 0)),
    "LOOKBACK_OPTION__FLOATING_STRIKE_LOOKBACK": ((0, 0, 0), (0, 50, 45)),
    "FORWARD_START_OPTION__FUTURE_STRIKE_FIXING": ((0, 0, 0), (0, 50, 45)),
    "LADDER_OPTION__TERM_DEFINED_LADDER": ((0, 150, 135), (0, 0, 0)),
    "SHARK_FIN_OPTION__TERM_DEFINED_COMMODITY_SHARK_FIN": ((0, 30, 27), (0, 25, 22.5)),
    "OTHER_SINGLE_UNDERLYING_OPTION__DIGITAL": ((0, 200, 180), (0, 0, 0)),
    "OTHER_SINGLE_UNDERLYING_OPTION__RANGE": ((0, 100, 90), (0, 0, 0)),
    "OTHER_SINGLE_UNDERLYING_OPTION__CORRIDOR": ((0, 40, 36), (0, 0, 0)),
    "OTHER_SINGLE_UNDERLYING_OPTION__RESET": ((0, 100, 90), (0, 50, 45)),
    "OTHER_SINGLE_UNDERLYING_OPTION__CHOOSER": ((0, 100, 90), (0, 50, 45)),
    "OTHER_SINGLE_UNDERLYING_OPTION__COMPOUND": ((-50, 100, 42.5), (0, 0, 0)),
}


class PathFamilyTests(unittest.TestCase):
    def test_all_matrix_structures_have_literal_scenario_oracles(self):
        self.assertEqual(set(build_cases()), set(ORACLE))
        for case_id, case in build_cases().items():
            self.assertEqual(case["manifest"]["classification"], "SYNTHETIC_TEST_ONLY")
            self.assertEqual(case["manifest"]["route_status"], "PLANNED")
            self.assertEqual(case["manifest"]["company_id"], "HUNAN_YUNENG_SYNTHETIC_TEST_CASE")
            self.assertEqual(case["manifest"]["base_fixture_ref"], "单企业业务基线.json")
            self.assertEqual(case["manifest"]["generation"], "SYN_COMPLETE_GENERATION_001")

    def test_before_and_after_event_paths_match_independent_cash_oracles(self):
        for case_id, case in build_cases().items():
            for direction, expected in zip(("high", "low"), ORACLE[case_id]):
                for stage in ("before", "after"):
                    with self.subTest(case_id=case_id, direction=direction, stage=stage):
                        result = run_case(case, case["scenarios"][f"{stage}_{direction}"])
                        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
                        self.assertEqual(result["classification"], "SYNTHETIC_TEST_ONLY")
                        self.assertEqual(result["cashflows_cny"], expected[:2])
                        self.assertAlmostEqual(result["scenario_present_value_cny"], expected[2])
                        self.assertEqual(result["event_state"],
                                         "PENDING" if stage == "before" else result["event_outcome"])
                        if stage == "before":
                            self.assertIsNone(result["event_outcome"])
                        else:
                            self.assertNotEqual(result["event_state"], "PENDING")

    def test_every_structure_has_a_rejected_negative_variant(self):
        for case_id, case in build_cases().items():
            with self.subTest(case_id=case_id):
                result = run_case(broken_case(case),
                                  case["scenarios"]["after_high"])
                self.assertEqual(result["status"], "INPUT_REJECTED", result)
                self.assertTrue(result["issues"])

    def test_observed_history_and_provenance_cannot_be_bypassed(self):
        case = build_cases()["BARRIER_OPTION__KNOCK_IN"]
        scenario = dict(case["scenarios"]["after_high"])
        scenario["event_observed_at"] = None
        self.assertEqual(run_case(case, scenario)["status"], "INPUT_REJECTED")
        scenario = dict(case["scenarios"]["after_high"])
        scenario["projected"] = (90, 110)
        self.assertEqual(run_case(case, scenario)["status"], "INPUT_REJECTED")
        bad = broken_case(case, "source")
        self.assertEqual(run_case(bad, case["scenarios"]["after_high"])["status"],
                         "INPUT_REJECTED")

    def test_paid_compound_exercise_is_history_after_the_event(self):
        case = build_cases()["OTHER_SINGLE_UNDERLYING_OPTION__COMPOUND"]
        before = run_case(case, case["scenarios"]["before_high"])
        after = run_case(case, case["scenarios"]["after_high"])
        self.assertEqual(before["remaining_present_value_at_base_cny"], 42.5)
        self.assertEqual(before["realized_event_cashflow_cny"], 0)
        self.assertEqual(after["remaining_present_value_at_base_cny"], 90)
        self.assertEqual(after["realized_event_cashflow_cny"], -50)


if __name__ == "__main__":
    unittest.main()
