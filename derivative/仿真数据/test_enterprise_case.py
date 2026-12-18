"""Behavior checks for the single-company synthetic commodity baseline."""

import copy
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from app.derivative.exposure_assessment import assess_affine_exposure
from app.derivative.input_acceptance import accept_input_bundle
from enterprise_case import build_enterprise_case
from simulate import validation_projection

REFS = {"reference_id": "SYN_FUTURE_PRICE", "underlying_ref": "SYN_FUTURE_001"}


class EnterpriseCaseTests(unittest.TestCase):
    def test_company_background_and_private_records_are_distinct(self):
        fixture = build_enterprise_case()
        self.assertEqual(fixture["public_background"]["company_name"],
                         "湖南裕能新能源电池材料股份有限公司")
        self.assertEqual(fixture["manifest"]["classification"],
                         "SYNTHETIC_TEST_ONLY")
        self.assertEqual(fixture["enterprise_test_ledger"]["classification"],
                         "SYNTHETIC_PRIVATE_RECORD")
        self.assertEqual(fixture["input_bundle"]["contracting_contexts"][0]
                         ["fields"]["signing_entity"]["value"],
                         "HUNAN_YUNENG_SYNTHETIC_TEST_CASE")
        self.assertFalse(accept_input_bundle(fixture["input_bundle"]).accepted)
        self.assertTrue(accept_input_bundle(validation_projection(fixture)).accepted)

    def test_purchase_sale_and_existing_hedge_leave_forty_tonnes(self):
        fixture = build_enterprise_case()
        result = assess_affine_exposure(validation_projection(fixture), **REFS)
        self.assertEqual(result.status, "DETERMINED")
        self.assertAlmostEqual(result.purchase_sensitivity, 70)
        self.assertAlmostEqual(result.sale_sensitivity, 20)
        self.assertAlmostEqual(result.existing_hedge_sensitivity, 10)
        self.assertAlmostEqual(result.residual_purchase_sensitivity, 40)
        self.assertEqual(result.unit, "tonne")

    def test_futures_terms_encode_linear_payoff_and_quantities(self):
        fixture = build_enterprise_case()
        terms = {term["term_id"]: term for term in fixture["input_bundle"]["terms_catalog"]}
        for term_id, quantity in (("SYN_EXISTING_FUTURE_001", 10),
                                  ("SYN_NEW_FUTURE_001", 40)):
            with self.subTest(term_id=term_id):
                term = terms[term_id]
                self.assertEqual(term["product_code"], "COMMODITY_LINEAR")
                self.assertEqual(term["fields"]["notional_schedule"]["value"]["rows"][0]["quantity"], quantity)
                payoff = term["fields"]["payoff_definition"]["value"]["expression"]
                self.assertEqual(payoff["op"], "SUBTRACT")
                self.assertEqual(payoff["args"][0]["ref_id"], "SYN_FUTURE_PRICE")
                self.assertEqual(payoff["args"][1]["value"], 100000)
                self.assertEqual(term["fields"]["exercise_rule"]["field_status"], "NOT_APPLICABLE")

    def test_unknown_business_quantity_stops_exposure(self):
        fixture = build_enterprise_case()
        claim = (fixture["input_bundle"]["exposure_inputs"][0]["business_legs"][0]
                 ["fields"]["quantity_schedule"])
        claim["value"] = None
        claim["field_status"] = "UNKNOWN"
        result = assess_affine_exposure(validation_projection(fixture), **REFS)
        self.assertEqual(result.status, "INPUT_GAP")
        self.assertIsNone(result.residual_purchase_sensitivity)

    def test_generation_mismatch_stops_exposure(self):
        fixture = build_enterprise_case()
        projected = validation_projection(fixture)
        result = assess_affine_exposure(projected, **REFS,
                                        expected_generation_id="OTHER_GENERATION")
        self.assertEqual(result.status, "INPUT_REJECTED")

    def test_price_formula_unit_mismatch_stops_exposure(self):
        fixture = build_enterprise_case()
        sale = fixture["input_bundle"]["exposure_inputs"][0]["business_legs"][1]
        factor = sale["fields"]["price_formula"]["value"]["expression"]["args"][1]["args"][0]
        factor["unit"] = "CNY/tonne"
        factor["currency"] = "CNY"
        result = assess_affine_exposure(validation_projection(fixture), **REFS)
        self.assertEqual(result.status, "INPUT_REJECTED")


if __name__ == "__main__":
    unittest.main()
