"""Checks for the shareable synthetic path supplements."""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from share_path_data import build_records
from path_family_runner import _payoff


class SharePathDataTests(unittest.TestCase):
    def test_all_17_structures_keep_base_identity_and_frozen_paths(self):
        records = build_records()
        self.assertEqual(len(records), 17)
        for key, (supplement, expected) in records.items():
            with self.subTest(key=key):
                self.assertEqual(supplement["classification"], "SYNTHETIC_TEST_ONLY")
                self.assertEqual(supplement["base_input_hash"], expected["base_input_hash"])
                self.assertEqual(supplement["generation_id"], expected["generation_id"])
                self.assertEqual(set(supplement["frozen_paths"]), {"BASE", "UP", "DOWN"})
                self.assertEqual(set(expected["scenario_cashflows_cny"]),
                                 {"BASE", "UP", "DOWN", "EDGE_TRIGGER"})
                self.assertEqual(expected["valuation_status"], "NOT_PROVIDED")
                self.assertEqual(len(supplement["negative_cases"]), 2)
                self.assertIn("right_and_state_terms.",
                              next(iter(supplement["negative_cases"][0]["mutation"])))
                self.assertEqual(supplement["negative_cases"][0]["expected_stop"],
                                 "STRUCTURE_TERM_INCOMPLETE")
                self.assertEqual(supplement["term_definition"]["quantity_tonnes"], 40)

    def test_independent_cashflows_cover_path_events_and_actual_scale(self):
        records = build_records()
        cases = {
            "ASIAN_OPTION__FIXED_STRIKE_AVERAGE": (0, 600000, 0),
            "BARRIER_OPTION__KNOCK_IN": (80000, 800000, 80000),
            "OTHER_SINGLE_UNDERLYING_OPTION__COMPOUND": (0, 600000, 0),
        }
        for key, totals in cases.items():
            with self.subTest(key=key):
                actual = records[key][1]["scenario_cashflows_cny"]
                self.assertEqual(tuple(sum(row["amount_cny"] for row in actual[s])
                                       for s in ("BASE", "UP", "DOWN")), totals)

    def test_literal_oracle_agrees_with_existing_payoff_tools_on_all_paths(self):
        for key, (supplement, expected) in build_records().items():
            definition = supplement["term_definition"]["right_and_state_terms"]
            for sid, rows in expected["scenario_cashflows_cny"].items():
                with self.subTest(key=key, scenario=sid):
                    path_data = (supplement["frozen_paths"].get(sid) or
                                 supplement["additional_test_paths"].get(sid))
                    path = tuple(path_data["path_cny_per_tonne"])
                    event, expiry, _ = _payoff(supplement["structure"], definition,
                                               path, False, path[-1])
                    self.assertEqual((event * 40, expiry * 40),
                                     (rows[0]["amount_cny"], rows[1]["amount_cny"]))

    def test_written_sidecars_match_the_corresponding_full_product_inputs(self):
        for key, (supplement, expected) in build_records().items():
            with self.subTest(key=key):
                full = json.loads((HERE / "全产品输入" / f"{key}.json").read_text(encoding="utf-8"))
                saved_supplement = json.loads((HERE / "共享补充数据" / f"{key}.json").read_text(encoding="utf-8"))
                saved_expected = json.loads((HERE / "共享预期答案" / f"{key}.json").read_text(encoding="utf-8"))
                self.assertEqual(supplement, saved_supplement)
                self.assertEqual(expected, saved_expected)
                self.assertEqual(saved_supplement["base_input_hash"], full["input_bundle"]["input_hash"])


if __name__ == "__main__":
    unittest.main()
