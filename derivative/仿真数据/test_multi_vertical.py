"""Independent frozen cash oracle and failure gates for matrix multi options."""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from all_products import _matrix, build_scenario
from multi_vertical import run_multi_vertical
from simulate import _digest

ORACLE = json.loads((HERE / "单企业多标的独立答案.json").read_text(encoding="utf-8"))
PRODUCT = next(p for p in _matrix()["products"]
               if p["product_code"] == "MULTI_UNDERLYING_OPTION")


def _fixture(structure):
    return build_scenario(PRODUCT, structure)


def _rehash(fixture):
    raw = fixture["input_bundle"]
    raw["input_hash"] = _digest(raw)
    fixture["scenario_set"]["base_input_hash"] = raw["input_hash"]
    fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])


class MultiVerticalTests(unittest.TestCase):
    def test_all_five_structures_share_enterprise_and_match_independent_oracle(self):
        for structure in PRODUCT["structures"]:
            with self.subTest(structure=structure):
                result = run_multi_vertical(_fixture(structure))
                self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
                self.assertEqual(result["company_id"], ORACLE["company_id"])
                self.assertEqual(result["residual_tonnes"], ORACLE["residual_tonnes"])
                self.assertEqual(result["premium_cny"], ORACLE["premium_cny"])
                self.assertEqual(result["fee_cny"], ORACLE["fee_cny"])
                self.assertEqual(result["strike_cny_per_tonne"],
                                 ORACLE[structure]["strike_cny_per_tonne"])
                self.assertEqual(result["pricing_status"], "NOT_PRICED_CORRELATION_NOT_USED")
                for scenario in ("BASE", "UP", "DOWN"):
                    row = result["scenarios"][scenario]
                    self.assertEqual(row["baseline_cny"], ORACLE["baseline_cny"][scenario])
                    self.assertEqual(row["option_payoff_cny"],
                                     ORACLE[structure]["option_payoff_cny"][scenario])
                    self.assertEqual(row["adopted_cny"],
                                     ORACLE[structure]["adopted_cny"][scenario])

    def test_calendar_uses_first_fixing_for_first_leg_and_second_for_second(self):
        result = run_multi_vertical(_fixture("CALENDAR_SPREAD"))
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
        self.assertEqual(result["scenarios"]["UP"]["first_fixing_cny_per_tonne"], 110000)
        self.assertEqual(result["scenarios"]["UP"]["second_fixing_cny_per_tonne"], 102000)

    def test_calendar_base_second_fixing_must_match_second_component_quote(self):
        fixture = _fixture("CALENDAR_SPREAD")
        base = fixture["scenario_set"]["scenarios"][0]
        base["second_future_path_cny_per_tonne"][1] = 99000
        _rehash(fixture)
        self.assertIn("BASE_COMPONENT_PRICE_MISMATCH",
                      run_multi_vertical(fixture)["issues"])

    def test_missing_second_scenario_path_blocks_payoff(self):
        fixture = _fixture("BASKET")
        fixture["scenario_set"]["scenarios"][1]["second_future_path_cny_per_tonne"] = []
        _rehash(fixture)
        self.assertIn("JOINT_SCENARIO_PATH_MISMATCH",
                      run_multi_vertical(fixture)["issues"])

    def test_second_underlying_terminal_price_changes_basket_payoff(self):
        fixture = _fixture("BASKET")
        fixture["scenario_set"]["scenarios"][1]["second_future_path_cny_per_tonne"][1] += 3000
        _rehash(fixture)
        result = run_multi_vertical(fixture)
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
        self.assertEqual(result["scenarios"]["UP"]["baseline_cny"],
                         ORACLE["baseline_cny"]["UP"])
        self.assertEqual(result["scenarios"]["UP"]["option_payoff_cny"],
                         ORACLE["BASKET"]["option_payoff_cny"]["UP"] + 48000)

    def test_strike_expression_conflict_blocks(self):
        fixture = _fixture("COMMODITY_SPREAD")
        fixture["input_bundle"]["terms_catalog"][0]["fields"]["strike"]["value"] = 3000
        _rehash(fixture)
        self.assertIn("PAYOFF_STRIKE_MISMATCH", run_multi_vertical(fixture)["issues"])

    def test_wrong_premium_contract_context_blocks(self):
        fixture = _fixture("BEST_OF")
        ask = next(q for q in fixture["input_bundle"]["market_snapshots"][0]["quotes"]
                   if q["quote_id"] == "SYN_OPTION_ASK")
        ask["fields"]["quote_convention"]["value"]["instrument_ref"] = "OTHER_TERM"
        _rehash(fixture)
        self.assertIn("PREMIUM_QUOTE_CONTEXT_MISMATCH", run_multi_vertical(fixture)["issues"])

    def test_missing_second_component_quote_blocks(self):
        fixture = _fixture("WORST_OF")
        quote = next(q for q in fixture["input_bundle"]["market_snapshots"][0]["quotes"]
                     if q["quote_id"] == "SYN_SECOND_FUTURE")
        quote["fields"]["price_or_volatility"]["field_status"] = "UNKNOWN"
        quote["fields"]["price_or_volatility"]["value"] = None
        _rehash(fixture)
        self.assertEqual(run_multi_vertical(fixture)["status"], "INPUT_REJECTED")


if __name__ == "__main__":
    unittest.main()
