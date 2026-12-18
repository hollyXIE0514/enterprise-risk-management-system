"""Same-company matrix European call: direct term mapping and cash oracle."""

import math
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from all_products import _matrix, build_scenario
from option_vertical import run_option_vertical
from simulate import _digest

ORACLE = json.loads((HERE / "单企业普通期权独立答案.json").read_text(encoding="utf-8"))


def _fixture(structure="EUROPEAN_CALL"):
    product = next(p for p in _matrix()["products"]
                   if p["product_code"] == "VANILLA_OPTION")
    return build_scenario(product, structure)


def _rehash(fixture):
    raw = fixture["input_bundle"]
    raw["input_hash"] = _digest(raw)
    fixture["scenario_set"]["base_input_hash"] = raw["input_hash"]
    fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])


class OptionVerticalTests(unittest.TestCase):
    def test_matrix_call_uses_same_enterprise_business_and_market(self):
        fixture = _fixture()
        result = run_option_vertical(fixture)
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
        self.assertEqual(result["company_id"], "HUNAN_YUNENG_SYNTHETIC_TEST_CASE")
        self.assertEqual(result["residual_tonnes"], 40)
        self.assertEqual(result["premium_cny"], ORACLE["premium_cny"])
        self.assertEqual(result["fee_cny"], ORACLE["fee_cny"])
        self.assertAlmostEqual(result["theoretical_unit_value_cny_per_tonne"],
                               98000 * math.erf(0.05), places=8)
        for name, expected in ORACLE["EUROPEAN_CALL"].items():
            with self.subTest(name=name):
                self.assertEqual(result["scenarios"][name]["baseline_cny"],
                                 expected["baseline_cny"])
                self.assertEqual(result["scenarios"][name]["adopted_cny"],
                                 expected["adopted_cny"])

    def test_missing_volatility_blocks_option_only(self):
        fixture = _fixture()
        quote = next(q for q in fixture["input_bundle"]["market_snapshots"][0]["quotes"]
                     if q["quote_id"] == "SYN_OPTION_VOL")
        quote["fields"]["price_or_volatility"]["value"] = None
        quote["fields"]["price_or_volatility"]["field_status"] = "UNKNOWN"
        _rehash(fixture)
        self.assertEqual(run_option_vertical(fixture)["status"], "INPUT_REJECTED")

    def test_quantity_not_equal_to_exposure_blocks_option(self):
        fixture = _fixture()
        term = fixture["input_bundle"]["terms_catalog"][0]
        term["fields"]["notional_schedule"]["value"]["rows"][0]["quantity"] = 39
        _rehash(fixture)
        result = run_option_vertical(fixture)
        self.assertEqual(result["status"], "INPUT_REJECTED")
        self.assertIn("OPTION_QUANTITY_MISMATCH", result["issues"])

    def test_european_put_calculates_even_when_not_suitable_for_upside_risk(self):
        result = run_option_vertical(_fixture("EUROPEAN_PUT"))
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
        self.assertEqual(result["option_type"], "PUT")
        for name, expected in ORACLE["EUROPEAN_PUT"].items():
            self.assertEqual(result["scenarios"][name]["adopted_cny"],
                             expected["adopted_cny"])


if __name__ == "__main__":
    unittest.main()
