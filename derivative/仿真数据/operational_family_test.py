"""Batch seven: literal, independently worked operational cash-flow oracles."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from operational_family_cases import CASES
from operational_family_runner import run_case


# Cash is the holder's signed CNY cash flow. The final column is the
# discounted sum with factors 1, .9, .8, calculated outside the runner.
ORACLE = {
    "ACCUMULATOR": ([4, 2, 0], [-4, 4, 0], -0.4, "KNOCKED_OUT"),
    "DEACCUMULATOR": ([4, 2, 0], [-4, 4, 0], -0.4, "KNOCKED_OUT"),
    "TARGET_REDEMPTION": ([4, 1.25, 0], [-4, 5, 0], 0.5, "TARGET_REACHED"),
    "SWING": ([1, 0, 2], [-2, 0, 10], 6, "SETTLED"),
    "FLEXIBLE_DELIVERY": ([1, 2, 1], [-2, 4, 5], 5.6, "SETTLED"),
    "STORAGE": ([2, -1, -1], [-18, 11, 14], 3.1, "SETTLED"),
    "TOLLING": ([1, 0, 2], [6, 0, 14], 17.2, "SETTLED"),
}


class OperationalFamilyTests(unittest.TestCase):
    def test_every_structure_matches_literal_state_and_cash_oracle(self):
        self.assertEqual(set(CASES), set(ORACLE))
        for name, (quantities, cash, npv, terminal) in ORACLE.items():
            with self.subTest(name=name):
                result = run_case(CASES[name])
                self.assertEqual(result["status"], "TEST_ONLY_PATH_CASHFLOW", result)
                self.assertEqual(result["classification"], "SYNTHETIC_TEST_ONLY")
                self.assertEqual([x["quantity"] for x in result["periods"]], quantities)
                self.assertEqual([x["cashflow"] for x in result["periods"]], cash)
                self.assertAlmostEqual(result["discounted_cashflow"], npv)
                self.assertEqual(result["terminal_state"], terminal)
                self.assertEqual(result["company_id"], "HUNAN_YUNENG_SYNTHETIC_TEST_CASE")
                self.assertEqual(CASES[name]["manifest"]["generation_id"],
                                 "SYN_COMPLETE_GENERATION_001")

    def test_extreme_accumulator_loss_preserves_doubled_obligation(self):
        case = deepcopy(CASES["ACCUMULATOR"])
        case["market"]["spot"] = [1, 1, 1]
        result = run_case(case)
        self.assertEqual([x["quantity"] for x in result["periods"]], [4, 4, 4])
        self.assertEqual([x["cashflow"] for x in result["periods"]], [-36, -36, -36])
        self.assertEqual(result["terminal_state"], "SETTLED")

    def test_each_structure_rejects_missing_required_term(self):
        missing = {
            "ACCUMULATOR": "adverse_multiplier",
            "DEACCUMULATOR": "knockout_level",
            "TARGET_REDEMPTION": "target_gain",
            "SWING": "total_min",
            "FLEXIBLE_DELIVERY": "terminal_quantity",
            "STORAGE": "loss_per_period",
            "TOLLING": "output_yield",
        }
        for name, case in CASES.items():
            with self.subTest(name=name):
                bad = deepcopy(case)
                del bad["terms"][missing[name]]
                self.assertEqual(run_case(bad)["status"], "INPUT_REJECTED")

    def test_operational_capacity_nomination_and_terminal_fail_closed(self):
        for name, field, replacement in (
            ("SWING", "nomination", [3, 0, 2]),
            ("FLEXIBLE_DELIVERY", "nomination", [1, 2, 0]),
            ("STORAGE", "nomination", [3, -1, -2]),
            ("TOLLING", "nomination", [1, 0, 3]),
        ):
            with self.subTest(name=name):
                bad = deepcopy(CASES[name])
                bad["terms"][field] = replacement
                self.assertEqual(run_case(bad)["status"], "INPUT_REJECTED")

    def test_missing_approval_or_seasoned_state_rejects(self):
        for name, field in (("ACCUMULATOR", "prior_quantity"),
                            ("TARGET_REDEMPTION", "prior_gain"),
                            ("STORAGE", "initial_inventory")):
            with self.subTest(name=name):
                bad = deepcopy(CASES[name])
                del bad["terms"][field]
                self.assertEqual(run_case(bad)["status"], "INPUT_REJECTED")
        bad = deepcopy(CASES["SWING"])
        bad["manifest"]["permission"] = "DENIED"
        self.assertEqual(run_case(bad)["status"], "INPUT_REJECTED")

    def test_prior_termination_and_target_progress_prevent_new_obligation(self):
        stopped = deepcopy(CASES["ACCUMULATOR"])
        stopped["terms"]["prior_terminated"] = True
        result = run_case(stopped)
        self.assertEqual([x["quantity"] for x in result["periods"]], [0, 0, 0])
        self.assertEqual(result["terminal_state"], "PRIOR_TERMINATED")

        redeemed = deepcopy(CASES["TARGET_REDEMPTION"])
        redeemed["terms"]["prior_gain"] = 6
        result = run_case(redeemed)
        self.assertEqual([x["cashflow"] for x in result["periods"]], [0, 0, 0])
        self.assertEqual(result["terminal_state"], "PRIOR_TERMINATED")

    def test_event_order_and_operational_loss_are_not_inferred(self):
        bad = deepcopy(CASES["ACCUMULATOR"])
        bad["terms"]["event_order"] = "QUANTITY_BEFORE_KNOCKOUT"
        self.assertEqual(run_case(bad)["status"], "INPUT_REJECTED")
        bad = deepcopy(CASES["STORAGE"])
        bad["terms"]["loss_per_period"] = 0.1
        self.assertEqual(run_case(bad)["status"], "INPUT_REJECTED")


if __name__ == "__main__":
    unittest.main()
