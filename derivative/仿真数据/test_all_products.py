"""Matrix coverage and honest data-readiness checks for synthetic products."""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "backend"))

from app.derivative.input_acceptance import accept_input_bundle
from all_products import audit_scenario, build_all_scenarios, build_negative_scenarios
from simulate import validation_projection

MATRIX = json.loads((ROOT / "docs/d0/commodity-product-matrix.json").read_text(encoding="utf-8"))


class AllProductTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios = build_all_scenarios()

    def test_every_catalog_structure_has_distinct_fixture(self):
        expected = {f"{p['product_code']}__{s}" for p in MATRIX["products"]
                    for s in p["structures"]}
        self.assertEqual(set(self.scenarios), expected)
        self.assertEqual(len(self.scenarios), 57)
        ids = [f["input_bundle"]["bundle_id"] for f in self.scenarios.values()]
        self.assertEqual(len(set(ids)), len(ids))

    def test_every_structure_shares_one_enterprise_case_and_private_ledger(self):
        generation_ids = set()
        case_ids = set()
        for fixture in self.scenarios.values():
            bundle = fixture["input_bundle"]
            generation_ids.add(bundle["generation_id"])
            case_ids.add(bundle["case_bundle_id"])
            self.assertEqual(bundle["company_id"],
                             "HUNAN_YUNENG_SYNTHETIC_TEST_CASE")
            self.assertEqual(len(bundle["exposure_inputs"][0]["business_legs"]), 2)
            self.assertEqual(fixture["enterprise_test_ledger"]["classification"],
                             "SYNTHETIC_PRIVATE_RECORD")
            self.assertEqual(fixture["manifest"]["base_fixture_ref"],
                             "单企业业务基线.json")
            self.assertEqual(sum(row["quantity"] for row in bundle["terms_catalog"][0]
                                 ["fields"]["notional_schedule"]["value"]["rows"]), 40)
        self.assertEqual(generation_ids, {"SYN_COMPLETE_GENERATION_001"})
        self.assertEqual(case_ids, {"SYN_COMPLETE_CASE_001"})

    def test_each_fixture_has_complete_term_and_market_requirements(self):
        by_code = {p["product_code"]: p for p in MATRIX["products"]}
        for key, fixture in self.scenarios.items():
            with self.subTest(key=key):
                code, structure = key.split("__", 1)
                p = by_code[code]
                self.assertEqual(fixture["manifest"]["product_matrix_version"],
                                 MATRIX["matrix_version"])
                self.assertEqual(fixture["manifest"]["structure"], structure)
                fields = fixture["input_bundle"]["terms_catalog"][0]["fields"]
                self.assertTrue(set(p["required_term_fields"]) <= set(fields))
                self.assertTrue(all(fields[name]["value"] is not None
                                    for name in p["required_term_fields"]))
                refs = fixture["scenario_market_refs"]
                self.assertEqual(set(refs), set(p["required_market_fields"]))
                quote_ids = {q["quote_id"] for q in fixture["input_bundle"]
                             ["market_snapshots"][0]["quotes"]}
                self.assertTrue(all(set(ids) <= quote_ids for ids in refs.values()))

    def test_specialized_structures_have_substantive_terms(self):
        future = self.scenarios["COMMODITY_LINEAR__FUTURE"]["input_bundle"]["terms_catalog"][0]
        self.assertEqual(future["venue_type"], "EXCHANGE")
        self.assertEqual(future["fields"]["exercise_rule"]["field_status"],
                         "NOT_APPLICABLE")
        self.assertEqual(future["fields"]["futures_entry_price"]["value"], 100000)
        self.assertEqual(future["fields"]["mark_schedule"]["value"]["dates"],
                         ["2030-01-01", "2030-07-01"])
        self.assertTrue(all(event["event_id"].startswith(future["term_id"])
                            for event in future["events"]))
        linear = self.scenarios["COMMODITY_LINEAR__BASIS_SWAP"]
        self.assertEqual(len(linear["input_bundle"]["terms_catalog"][0]
                             ["fields"]["payment_schedule"]["value"]["dates"]), 2)
        combo = self.scenarios["BUTTERFLY_SPREAD__CALL_BUTTERFLY"]
        self.assertEqual(len(combo["input_bundle"]["terms_catalog"][0]
                             ["fields"]["leg_terms"]["value"]), 3)
        multi = self.scenarios["MULTI_UNDERLYING_OPTION__BASKET"]
        self.assertEqual(len(multi["input_bundle"]["terms_catalog"][0]
                             ["underlying_refs"]), 2)
        operational = self.scenarios["OPERATIONAL_OPTIONALITY__STORAGE"]
        self.assertIn("inventory_capacity", operational["input_bundle"]
                      ["terms_catalog"][0]["fields"]["operational_constraints"]["value"])

    def test_payoff_definition_tracks_structure_instead_of_reusing_long_call(self):
        for key, fixture in self.scenarios.items():
            with self.subTest(key=key):
                payoff = (fixture["input_bundle"]["terms_catalog"][0]["fields"]
                          ["payoff_definition"]["value"])
                self.assertEqual(payoff["structure_code"], key.split("__", 1)[1])
                self.assertEqual(payoff["product_code"], key.split("__", 1)[0])
        put = self.scenarios["VANILLA_OPTION__EUROPEAN_PUT"]
        expression = (put["input_bundle"]["terms_catalog"][0]["fields"]
                      ["payoff_definition"]["value"]["expression"])
        self.assertEqual(expression["args"][0]["args"][0]["op"], "CONSTANT")
        butterfly = self.scenarios["BUTTERFLY_SPREAD__CALL_BUTTERFLY"]
        expression = (butterfly["input_bundle"]["terms_catalog"][0]["fields"]
                      ["payoff_definition"]["value"]["expression"])
        self.assertEqual(expression["op"], "ADD")
        self.assertEqual(len(expression["args"]), 3)

    def test_combination_legs_each_have_bid_and_ask(self):
        fixture = self.scenarios["BUTTERFLY_SPREAD__CALL_BUTTERFLY"]
        quote_ids = {q["quote_id"] for q in fixture["input_bundle"]
                     ["market_snapshots"][0]["quotes"]}
        for number in range(1, 4):
            self.assertIn(f"SYN_LEG_{number}_BID", quote_ids)
            self.assertIn(f"SYN_LEG_{number}_ASK", quote_ids)

    def test_put_spreads_have_correct_direction_by_strike(self):
        bull = self.scenarios["BULL_SPREAD__BULL_PUT"]["input_bundle"]
        bear = self.scenarios["BEAR_SPREAD__BEAR_PUT"]["input_bundle"]
        bull_legs = bull["terms_catalog"][0]["fields"]["leg_terms"]["value"]
        bear_legs = bear["terms_catalog"][0]["fields"]["leg_terms"]["value"]
        self.assertEqual([(x["strike"], x["side"]) for x in bull_legs],
                         [(95000, "LONG"), (105000, "SHORT")])
        self.assertEqual([(x["strike"], x["side"]) for x in bear_legs],
                         [(95000, "SHORT"), (105000, "LONG")])

    def test_early_exercise_and_multi_quotes_match_each_contract(self):
        for structure in ("AMERICAN_CALL", "AMERICAN_PUT",
                          "BERMUDAN_CALL", "BERMUDAN_PUT"):
            fixture = self.scenarios["VANILLA_OPTION__" + structure]
            raw = fixture["input_bundle"]
            term = raw["terms_catalog"][0]
            fields = term["fields"]
            style = structure.split("_", 1)[0]
            self.assertEqual(fields["exercise_rule"]["value"]["style"], style)
            self.assertEqual(fields["exercise_schedule"]["value"]["style"], style)
            ask = next(q for q in raw["market_snapshots"][0]["quotes"]
                       if q["quote_id"] == "SYN_OPTION_ASK")
            convention = ask["fields"]["quote_convention"]["value"]
            self.assertEqual(convention["instrument_ref"], term["term_id"])
            self.assertEqual(convention["exercise_style"], style)
        for structure in ("COMMODITY_SPREAD", "CALENDAR_SPREAD", "BASKET",
                          "BEST_OF", "WORST_OF"):
            raw = self.scenarios["MULTI_UNDERLYING_OPTION__" + structure]["input_bundle"]
            term = raw["terms_catalog"][0]
            payoff = term["fields"]["payoff_definition"]["value"]
            self.assertNotIn("CONTRACT_STATE_REFERENCE", payoff["expression_kind"])
            ask = next(q for q in raw["market_snapshots"][0]["quotes"]
                       if q["quote_id"] == "SYN_OPTION_ASK")
            convention = ask["fields"]["quote_convention"]["value"]
            self.assertEqual(convention["instrument_ref"], term["term_id"])
            self.assertEqual(convention["strike"], term["fields"]["strike"]["value"])

    def test_each_fixture_remains_synthetic_and_passes_structural_audit(self):
        for key, fixture in self.scenarios.items():
            with self.subTest(key=key):
                self.assertFalse(accept_input_bundle(fixture["input_bundle"]).accepted)
                self.assertTrue(accept_input_bundle(validation_projection(fixture)).accepted)
                result = audit_scenario(fixture)
                self.assertEqual(result["status"], "STRUCTURAL_FIXTURE_READY", result)
                self.assertEqual(result["product_support_status"], "PLANNED")
                self.assertFalse(result["pricing_input_ready"])
                self.assertIn("TERM_TO_MODEL_ADAPTER_NOT_CONNECTED",
                              result["pricing_blockers"])

    def test_each_structure_negative_missing_special_term_is_blocked(self):
        negatives = build_negative_scenarios()
        self.assertEqual(set(negatives), set(self.scenarios))
        for key, fixture in negatives.items():
            with self.subTest(key=key):
                report = audit_scenario(fixture)
                self.assertEqual(report["status"], "DATA_NOT_READY")
                self.assertIn("REQUIRED_TERM_UNKNOWN", report["issues"])


if __name__ == "__main__":
    unittest.main()
