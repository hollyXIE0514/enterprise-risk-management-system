"""Cross-check isolated runs against the full single-enterprise matrix."""

import sys
import unittest
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from product_run_ledger import build_run_ledger


class ProductRunLedgerTests(unittest.TestCase):
    def test_saved_structural_report_agrees_with_all_ready_cases(self):
        report = json.loads((HERE / "全产品核验.json").read_text(encoding="utf-8"))
        self.assertEqual(report["structural_fixtures_ready"], 57)
        self.assertEqual(report["negative_blocked"], 57)

    def test_every_matrix_structure_has_positive_and_negative_synthetic_run(self):
        ledger = build_run_ledger()
        self.assertEqual(ledger["company_id"], "HUNAN_YUNENG_SYNTHETIC_TEST_CASE")
        self.assertEqual(ledger["generation_id"], "SYN_COMPLETE_GENERATION_001")
        self.assertEqual(ledger["product_codes"], 19)
        self.assertEqual(ledger["structures"], 57)
        self.assertEqual(ledger["positive_scenario_runs"], 118)
        self.assertEqual(ledger["negative_structures_rejected"], 57)
        self.assertEqual(ledger["input_mapping_connected_structures"], 29)
        self.assertEqual(len(ledger["input_mapping_unconnected_keys"]), 28)
        self.assertEqual(ledger["input_mapping_status"], "PARTIAL_TEST_ONLY_29_OF_57")
        self.assertEqual(len(ledger["cases"]), 57)
        for key, case in ledger["cases"].items():
            with self.subTest(key=key):
                self.assertEqual(case["structural_status"], "STRUCTURAL_FIXTURE_READY")
                self.assertEqual(case["company_id"], ledger["company_id"])
                self.assertEqual(case["generation_id"], ledger["generation_id"])
                self.assertEqual(case["positive_status"], "TEST_ONLY_CALCULATED")
                self.assertEqual(case["negative_status"], "INPUT_REJECTED")
                self.assertEqual(case["production_route_status"], "PLANNED")
                connected = key in {
                                     "COMMODITY_LINEAR__FUTURE",
                                     "COMMODITY_LINEAR__FORWARD",
                                     "COMMODITY_LINEAR__FIXED_FLOATING_SWAP",
                                     "COMMODITY_LINEAR__BASIS_SWAP",
                                     "COMMODITY_LINEAR__INDEX_SWAP",
                                     "VANILLA_OPTION__EUROPEAN_CALL",
                                     "VANILLA_OPTION__EUROPEAN_PUT",
                                     "VANILLA_OPTION__AMERICAN_CALL",
                                     "VANILLA_OPTION__AMERICAN_PUT",
                                     "VANILLA_OPTION__BERMUDAN_CALL",
                                     "VANILLA_OPTION__BERMUDAN_PUT"} or key.startswith(
                                         "MULTI_UNDERLYING_OPTION__") or key.split("__", 1)[0] in {
                                             "STRADDLE", "STRANGLE", "STRIP", "STRAP",
                                             "BUTTERFLY_SPREAD", "BULL_SPREAD", "BEAR_SPREAD"}
                self.assertEqual(case["input_mapping_status"],
                                 "TEST_ONLY_CONNECTED" if connected else "NOT_CONNECTED")
        future = ledger["cases"]["COMMODITY_LINEAR__FUTURE"]
        self.assertEqual(future["enterprise_vertical"]["residual_tonnes"], 40)
        forward = ledger["cases"]["COMMODITY_LINEAR__FORWARD"]
        self.assertEqual(forward["enterprise_vertical"]["credit_charge_cny"], 4000)
        swap = ledger["cases"]["COMMODITY_LINEAR__FIXED_FLOATING_SWAP"]
        self.assertEqual(swap["enterprise_vertical"]["period_quantities_tonnes"], [20, 20])
        option = ledger["cases"]["VANILLA_OPTION__EUROPEAN_CALL"]
        self.assertEqual(option["enterprise_vertical"]["premium_cny"], 224000)
        put = ledger["cases"]["VANILLA_OPTION__EUROPEAN_PUT"]
        self.assertEqual(put["enterprise_vertical"]["option_type"], "PUT")


if __name__ == "__main__":
    unittest.main()
