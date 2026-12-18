"""Seven matrix-bound synthetic path vectors and fail-closed counterexamples."""

import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from all_products import build_scenario
from shared_operational_bridge import (
    EXPECTED_DIR, HAND_ORACLE, INPUT_DIR, _product, apply_negative_variant, build_expected,
    build_supplement, replay_supplement,
)


class SharedOperationalBridgeTests(unittest.TestCase):
    def test_seven_files_match_baseline_and_hand_oracle(self):
        self.assertEqual(len(HAND_ORACLE), 7)
        for structure, hand in HAND_ORACLE.items():
            with self.subTest(structure=structure):
                generated = build_supplement(structure)
                name = f"{generated['product_code']}__{structure}.json"
                saved = json.loads((INPUT_DIR / name).read_text(encoding="utf-8"))
                expected = json.loads((EXPECTED_DIR / name).read_text(encoding="utf-8"))
                self.assertEqual(saved, generated)
                self.assertEqual(expected, build_expected(structure, saved))
                baseline = build_scenario(_product(structure), structure)
                self.assertEqual(saved["base_input_hash"], baseline["input_bundle"]["input_hash"])
                self.assertEqual(saved["scenario_set_id"], baseline["scenario_set"]["scenario_set_id"])
                self.assertEqual(saved["classification"], "SYNTHETIC_TEST_ONLY")
                self.assertEqual(saved["model_catalog_status"], "PLANNED")
                self.assertEqual(expected["valuation_status"], "PATH_CASHFLOW_ONLY")
                actual = replay_supplement(saved)
                self.assertEqual(actual["terminal_state"], hand["terminal_state"])
                self.assertEqual([p["quantity"] for p in actual["periods"]], hand["quantity"])
                self.assertEqual([p["cashflow"] for p in actual["periods"]], hand["cashflow_cny"])
                self.assertAlmostEqual(actual["discounted_cashflow"], hand["discounted_cashflow_cny"])
                self.assertAlmostEqual(sum(p["discounted_cashflow_cny"]
                                           for p in expected["scenario_cashflow"]),
                                       hand["discounted_cashflow_cny"])
                self.assertGreaterEqual(len(saved["negative_variants"]), 1)
                for variant in saved["negative_variants"]:
                    bad = apply_negative_variant(saved, variant)
                    with self.assertRaisesRegex(ValueError, variant["expected_issue_contains"]):
                        replay_supplement(bad)
                    self.assertEqual(variant["expected_status"], "INPUT_REJECTED")
                    self.assertEqual(variant["expected_stop_point"],
                                     "operational_family_runner.run_case")

    def test_baseline_version_and_permission_fail_closed(self):
        source = build_supplement("ACCUMULATOR")
        for key, value in (("base_input_hash", "stale"),
                           ("generation_id", "stale"),
                           ("scenario_set_id", "stale"),
                           ("permission", "DENIED"),
                           ("version", "unknown")):
            with self.subTest(key=key):
                bad = copy.deepcopy(source)
                bad[key] = value
                with self.assertRaises(ValueError):
                    replay_supplement(bad)

    def test_missing_or_invalid_terms_reject_each_structure(self):
        missing = {
            "ACCUMULATOR": "prior_terminated",
            "DEACCUMULATOR": "adverse_multiplier",
            "TARGET_REDEMPTION": "prior_gain",
            "SWING": "total_max",
            "FLEXIBLE_DELIVERY": "terminal_quantity",
            "STORAGE": "terminal_inventory",
            "TOLLING": "output_yield",
        }
        for structure, key in missing.items():
            with self.subTest(structure=structure):
                bad = build_supplement(structure)
                del bad["term_field_overrides"]["test_locked_path_terms"]["value"][key]
                with self.assertRaises(ValueError):
                    replay_supplement(bad)

    def test_locked_nomination_capacity_terminal_and_event_order_reject(self):
        faults = (
            ("ACCUMULATOR", "event_order", "QUANTITY_BEFORE_KNOCKOUT"),
            ("SWING", "nomination", [3, 0, 2]),
            ("FLEXIBLE_DELIVERY", "nomination", [1, 2, 0]),
            ("STORAGE", "nomination", [3, -1, -2]),
            ("TOLLING", "nomination", [1, 0, 3]),
        )
        for structure, key, value in faults:
            with self.subTest(structure=structure):
                bad = build_supplement(structure)
                bad["term_field_overrides"]["test_locked_path_terms"]["value"][key] = value
                with self.assertRaises(ValueError):
                    replay_supplement(bad)


if __name__ == "__main__":
    unittest.main()
