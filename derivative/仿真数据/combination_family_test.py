"""Independent, hand-computed acceptance checks for batch four."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from combination_family_fixture import build_cases, broken_case
from combination_family_runner import run_case


# Premium = signed bid/ask cost for ten units; payoffs are gross expiry cash.
# These literals were calculated from the leg terms, not from pricing functions.
HAND_ORACLE = {
    "STRADDLE__CALL_AND_PUT_SAME_STRIKE": (160, (200, 0, 200)),
    "STRANGLE__CALL_AND_PUT_DIFFERENT_STRIKES": (80, (100, 0, 100)),
    "STRIP__TERM_DEFINED_PUT_HEAVY_COMBINATION": (240, (400, 0, 200)),
    "STRAP__TERM_DEFINED_CALL_HEAVY_COMBINATION": (240, (200, 0, 400)),
    "BUTTERFLY_SPREAD__CALL_BUTTERFLY": (40, (0, 100, 0)),
    "BUTTERFLY_SPREAD__PUT_BUTTERFLY": (40, (0, 100, 0)),
    "BUTTERFLY_SPREAD__OTHER_VERIFIED_LEG_FORM": (0, (0, -100, 0)),
    "BULL_SPREAD__BULL_CALL": (110, (0, 100, 200)),
    "BULL_SPREAD__BULL_PUT": (-90, (-200, -100, 0)),
    "BULL_SPREAD__OTHER_VERIFIED_LEG_FORM": (70, (0, 100, 100)),
    "BEAR_SPREAD__BEAR_CALL": (-90, (0, -100, -200)),
    "BEAR_SPREAD__BEAR_PUT": (110, (200, 100, 0)),
    "BEAR_SPREAD__OTHER_VERIFIED_LEG_FORM": (70, (100, 100, 0)),
}


class CombinationFamilyTests(unittest.TestCase):
    def test_cases_share_single_synthetic_enterprise_baseline(self):
        for case in build_cases().values():
            self.assertEqual(case["manifest"]["company_id"],
                             "HUNAN_YUNENG_SYNTHETIC_TEST_CASE")
            self.assertEqual(case["manifest"]["base_fixture_ref"],
                             "单企业业务基线.json")
            self.assertEqual(case["manifest"]["generation_id"],
                             "SYN_COMPLETE_GENERATION_001")

    def test_every_structure_matches_independent_cash_oracle(self):
        cases = build_cases()
        self.assertEqual(set(cases), set(HAND_ORACLE))
        for case_id, (premium, payouts) in HAND_ORACLE.items():
            with self.subTest(case_id=case_id):
                result = run_case(cases[case_id])
                self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
                self.assertEqual(result["classification"], "SYNTHETIC_TEST_ONLY")
                self.assertAlmostEqual(result["net_premium"], premium)
                self.assertEqual(tuple(result["gross_payoff"][str(s)]
                                       for s in (80, 100, 120)), payouts)
                self.assertEqual(tuple(result["net_cashflow"][str(s)]
                                       for s in (80, 100, 120)),
                                 tuple(p - premium for p in payouts))
                self.assertEqual(len(result["leg_prices"]), len(cases[case_id]["terms"]["legs"]))

    def test_each_structure_has_a_rejected_negative_variant(self):
        for case_id, case in build_cases().items():
            with self.subTest(case_id=case_id):
                bad = broken_case(case)
                result = run_case(bad)
                self.assertEqual(result["status"], "INPUT_REJECTED", result)
                self.assertTrue(result["issues"])

    def test_quote_clock_depth_and_market_inputs_are_enforced(self):
        case = build_cases()["STRADDLE__CALL_AND_PUT_SAME_STRIKE"]
        for defect in ("stale", "depth", "crossed", "missing_vol", "other_snapshot"):
            with self.subTest(defect=defect):
                self.assertEqual(run_case(broken_case(case, defect))["status"],
                                 "INPUT_REJECTED")


if __name__ == "__main__":
    unittest.main()
