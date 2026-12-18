"""Output contract checks while product routes remain PLANNED."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from app.derivative.bundle_output import prepare_suspended_bundle
from app.derivative.exposure_assessment import assess_affine_exposure
from app.derivative.gates import load_gate_catalogs
from app.derivative.schema_validation import load_bundle_schema, validate_schema
from enterprise_case import build_enterprise_case
from simulate import validation_projection
from suspended_bundle import build_test_output


class SuspendedBundleTests(unittest.TestCase):
    def _build(self):
        fixture = build_enterprise_case()
        projected = validation_projection(fixture)
        assessment = assess_affine_exposure(
            projected, reference_id="SYN_FUTURE_PRICE",
            underlying_ref="SYN_FUTURE_001")
        return projected, assessment

    def test_schema_valid_and_route_stays_suspended(self):
        projected, assessment = self._build()
        result = prepare_suspended_bundle(
            projected, assessment, proposed_term_id="SYN_NEW_FUTURE_001",
            adverse_price_direction="UP", reason="ROUTE_PLANNED")
        decision = validate_schema(result, load_bundle_schema())
        self.assertTrue(decision.accepted, decision.issues[:6])
        self.assertEqual(result["exposures"][0]["fields"]["net_price_sensitive_quantity"]["value"], 40)
        self.assertEqual(result["proposals"][0]["branch_status"], "VALUATION_SUSPENDED")
        self.assertEqual(result["recommendations"][0]["branch_status"], "VALUATION_SUSPENDED")
        self.assertEqual(result["model_runs"], [])
        self.assertEqual(result["analysis_results"], [])
        self.assertEqual(result["input_hash"], projected["input_hash"])

    def test_bad_input_hash_rejected(self):
        projected, assessment = self._build()
        projected["input_version"] += 1
        with self.assertRaises(ValueError):
            prepare_suspended_bundle(projected, assessment,
                                     proposed_term_id="SYN_NEW_FUTURE_001",
                                     adverse_price_direction="UP", reason="ROUTE_PLANNED")

    def test_missing_term_rejected(self):
        projected, assessment = self._build()
        with self.assertRaises(ValueError):
            prepare_suspended_bundle(projected, assessment,
                                     proposed_term_id="MISSING",
                                     adverse_price_direction="UP", reason="ROUTE_PLANNED")

    def test_fixed_candidate_model_is_recorded_but_planned_route_stops(self):
        projected, assessment = self._build()
        catalogs = load_gate_catalogs()
        proposal = {
            "term_ids": ["SYN_NEW_FUTURE_001"],
            "pricing_model_id": "deterministic_cashflow",
            "numerical_method_id": "discounted_cashflow",
            "applicability_rule_id": "LINEAR_DCF",
            "assumptions": [], "rationale": "synthetic contractual cash flows",
            "catalog_version": catalogs.model_version,
            "rules_version": catalogs.route_version,
        }
        result = prepare_suspended_bundle(
            projected, assessment, proposed_term_id="SYN_NEW_FUTURE_001",
            adverse_price_direction="UP", reason="ROUTE_PLANNED",
            model_proposal=proposal)
        self.assertTrue(validate_schema(result, load_bundle_schema()).accepted)
        self.assertEqual(result["proposals"][0]["model_proposals"], [proposal])
        self.assertIn("ROUTE_NOT_ENABLED", result["proposals"][0]["rejection_reasons"])
        self.assertEqual(result["model_runs"], [])

    def test_no_llm_fixed_candidate_passes_intake_then_stops_at_route(self):
        output = build_test_output()
        self.assertEqual(output["candidate_origin"], "FIXED_SYNTHETIC_TEST_CANDIDATE")
        self.assertEqual(output["candidate_intake_status"], "UNVERIFIED")
        self.assertIn("ROUTE_NOT_ENABLED", output["proposals"][0]["rejection_reasons"])
        self.assertEqual(output["recommendations"][0]["branch_status"],
                         "VALUATION_SUSPENDED")
        self.assertEqual(len(output["contract_drafts"]), 1)
        draft = output["contract_drafts"][0]
        self.assertEqual(draft["status"], "CONTRACT_INCOMPLETE")
        self.assertEqual(draft["generation_id"], output["generation_id"])
        self.assertEqual(draft["input_hash"], output["input_hash"])
        self.assertEqual(draft["legs"][0]["fields"]["strike_or_fixed_price"]["value"], 100000)
        self.assertIsNone(output["selection_test_result"]["selected_id"])
        self.assertEqual(output["selection_test_result"]["excluded_ids"],
                         ["PROPOSAL_SYN_NEW_FUTURE_001"])


if __name__ == "__main__":
    unittest.main()
