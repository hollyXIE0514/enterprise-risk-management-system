"""Independent synthetic oracle and fail-closed bridge tests."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from all_products import _matrix, build_scenario
from simulate import _digest
from vanilla_vertical import run_vanilla_vertical


PRODUCT = next(p for p in _matrix()["products"] if p["product_code"] == "VANILLA_OPTION")
ORACLE = json.loads((HERE / "vanilla_vertical_oracle.json").read_text(encoding="utf-8"))


def _case(structure: str) -> dict:
    return build_scenario(PRODUCT, structure)


def _rehash(fixture: dict) -> None:
    raw = fixture["input_bundle"]
    raw["input_hash"] = _digest(raw)
    fixture["scenario_set"]["base_input_hash"] = raw["input_hash"]
    fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])


class VanillaVerticalTests(unittest.TestCase):
    def test_four_early_exercise_structures_use_enterprise_baseline(self):
        for structure in ("AMERICAN_CALL", "AMERICAN_PUT", "BERMUDAN_CALL", "BERMUDAN_PUT"):
            with self.subTest(structure=structure):
                fixture = _case(structure)
                result = run_vanilla_vertical(fixture)
                self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
                self.assertEqual(result["classification"], "SYNTHETIC_TEST_ONLY")
                self.assertEqual(result["product_support_status"], "PLANNED")
                self.assertEqual(result["company_id"], fixture["input_bundle"]["company_id"])
                self.assertEqual(result["generation_id"], fixture["input_bundle"]["generation_id"])
                self.assertEqual(result["option_term_id"], fixture["input_bundle"]["terms_catalog"][0]["term_id"])
                self.assertEqual(result["residual_tonnes"], 40)
                self.assertEqual(result["premium_cny"], ORACLE["premium_cny"])
                self.assertEqual(result["fee_cny"], ORACLE["fee_cny"])
                self.assertGreater(result["theoretical_unit_value_cny_per_tonne"], 0)
                self.assertIn("SETTLEMENT_LAG_NOT_PRICED", result["model_value_limit"])
                self.assertIn("independent_model_validation", result["unverified_stages"])
                self.assertEqual(result["scenario_path_limit"],
                                 "SYNTHETIC_WEEKDAY_PATH_NOT_OPTIMAL_EXERCISE_PROOF")
                expected = ORACLE[structure]
                for name, row in result["scenarios"].items():
                    self.assertEqual(row["baseline_cny"], ORACLE["baseline_cny"][name])
                    self.assertAlmostEqual(row["option_cashflow_cny"], expected["option_cashflow_cny"][name], places=5)
                    self.assertAlmostEqual(row["adopted_cny"], expected["adopted_cny"][name], places=5)
                    self.assertEqual(row["observed_path_exercise_date"],
                                     expected["observed_path_exercise_date"][name])
                    self.assertEqual(row["exercise_payment_date"],
                                     expected["exercise_payment_date"][name])

    def test_missing_or_conflicting_exercise_terms_stop_calculation(self):
        for structure in ("AMERICAN_CALL", "BERMUDAN_PUT"):
            with self.subTest(structure=structure):
                fixture = _case(structure)
                fixture["input_bundle"]["terms_catalog"][0]["fields"]["exercise_rule"]["value"]["style"] = "EUROPEAN"
                _rehash(fixture)
                self.assertEqual(run_vanilla_vertical(fixture)["issues"],
                                 ["EXERCISE_RULE_SCHEDULE_MISMATCH"])

    def test_quote_cannot_be_borrowed_from_other_option(self):
        for quote_id, expected_issue in (("SYN_OPTION_ASK", "OPTION_ASK_CONTEXT_MISMATCH"),
                                         ("SYN_OPTION_VOL", "OPTION_VOL_CONTEXT_MISMATCH")):
            with self.subTest(quote_id=quote_id):
                fixture = _case("AMERICAN_CALL")
                quote = next(q for q in fixture["input_bundle"]["market_snapshots"][0]["quotes"]
                             if q["quote_id"] == quote_id)
                quote["fields"]["quote_convention"]["value"]["exercise_style"] = "EUROPEAN"
                _rehash(fixture)
                self.assertEqual(run_vanilla_vertical(fixture)["issues"], [expected_issue])

    def test_unknown_strike_and_stale_input_stop_calculation(self):
        fixture = _case("BERMUDAN_CALL")
        strike = fixture["input_bundle"]["terms_catalog"][0]["fields"]["strike"]
        strike["value"] = None
        strike["field_status"] = "UNKNOWN"
        _rehash(fixture)
        self.assertEqual(run_vanilla_vertical(fixture)["status"], "INPUT_REJECTED")
        stale = _case("AMERICAN_PUT")
        stale["input_bundle"]["generation_id"] = "OTHER_GENERATION"
        self.assertEqual(run_vanilla_vertical(stale)["status"], "INPUT_REJECTED")

    def test_missing_daily_exercise_observation_stops_calculation(self):
        fixture = _case("AMERICAN_CALL")
        fixture["scenario_set"]["scenarios"][1]["exercise_price_path"].pop(1)
        fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])
        self.assertEqual(run_vanilla_vertical(fixture)["issues"],
                         ["EXERCISE_SCENARIO_PATH_MISMATCH"])

    def test_payoff_and_payment_rule_mismatch_stop_calculation(self):
        fixture = _case("BERMUDAN_PUT")
        fixture["input_bundle"]["terms_catalog"][0]["fields"]["payment_schedule"]["value"]["payment_rule"] = "AT_EXPIRY"
        _rehash(fixture)
        self.assertEqual(run_vanilla_vertical(fixture)["issues"], ["VANILLA_TERM_MISMATCH"])
        fixture = _case("BERMUDAN_PUT")
        fixture["input_bundle"]["terms_catalog"][0]["fields"]["payoff_definition"]["value"]["expression"]["args"][0]["args"][0]["value"] = 90000
        _rehash(fixture)
        self.assertEqual(run_vanilla_vertical(fixture)["issues"], ["VANILLA_PAYOFF_MISMATCH"])

    def test_periodic_and_swaption_structures_remain_unconnected(self):
        for structure in ("CAP", "FLOOR", "COLLAR", "COMMODITY_SWAPTION"):
            with self.subTest(structure=structure):
                result = run_vanilla_vertical(_case(structure))
                self.assertEqual(result["status"], "NOT_CONNECTED")
                self.assertEqual(result["issues"],
                                 ["PERIODIC_OR_SWAPTION_RUNTIME_MAPPING_NOT_CONNECTED"])
                self.assertEqual(result["product_support_status"], "PLANNED")


if __name__ == "__main__":
    unittest.main()
