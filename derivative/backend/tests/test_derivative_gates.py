"""Fail-closed checks using only published static catalogs, without case data."""

import sys
import json
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.gates import (
    GateDecision,
    _check_fields,
    _finite_number,
    load_gate_catalogs,
    validate_contract_draft,
    validate_model_proposal,
    validate_report_handoff,
)


class DerivativeGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogs = load_gate_catalogs()

    def test_static_catalogs_cover_every_product_without_enabling_pricing(self):
        products = set(self.catalogs.products)
        covered = {code for route in self.catalogs.routes.values()
                   for code in route["product_codes"]}
        self.assertEqual(covered, products)
        self.assertTrue(all(route["status"] == "PLANNED"
                            for route in self.catalogs.routes.values()))
        self.assertTrue(all(not model["selection_enabled"]
                            for model in self.catalogs.models.values()))

    def test_catalog_route_cannot_be_used_before_enabled(self):
        route = self.catalogs.routes["LINEAR_DCF"]
        proposal = {
            "pricing_model_id": route["model_id"],
            "numerical_method_id": route["method_ids"][0],
            "applicability_rule_id": route["rule_id"],
            "catalog_version": self.catalogs.model_version,
            "rules_version": self.catalogs.route_version,
        }
        result = validate_model_proposal(proposal, "COMMODITY_LINEAR", self.catalogs,
                                         condition_checker=lambda _route, _proposal: GateDecision(()))
        self.assertFalse(result.accepted)
        self.assertIn("ROUTE_NOT_ENABLED", result.codes)

    def test_unknown_model_is_rejected_before_pricing(self):
        result = validate_model_proposal({"pricing_model_id": "unknown"},
                                         "COMMODITY_LINEAR", self.catalogs)
        self.assertFalse(result.accepted)
        self.assertIn("UNKNOWN_MODEL_OR_METHOD", result.codes)

    def test_route_for_another_product_is_rejected(self):
        route = self.catalogs.routes["FUTURES_EUROPEAN_BLACK76"]
        proposal = {
            "pricing_model_id": route["model_id"],
            "numerical_method_id": route["method_ids"][0],
            "applicability_rule_id": route["rule_id"],
            "catalog_version": self.catalogs.model_version,
            "rules_version": self.catalogs.route_version,
        }
        result = validate_model_proposal(proposal, "COMMODITY_LINEAR", self.catalogs)
        self.assertIn("UNSUPPORTED_FEATURE_COMBINATION", result.codes)

    def test_contract_rules_only_require_riskcase_context_fields(self):
        schema_path = Path(__file__).resolve().parents[2] / "docs/d0/agent-bundles.v2.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        available = set(schema["$defs"]["ContractingContext"]["properties"]["fields"]["allOf"][1]["required"])
        for venue in self.catalogs.contract_rules["venue_conditions"]:
            self.assertLessEqual(set(venue["required_context"]), available)
        self.assertTrue(self.catalogs.required_term_fields)

    def test_not_applicable_requires_an_explicit_catalog_rule(self):
        issues = []
        field = {"field_status": "NOT_APPLICABLE", "verification_status": "NOT_APPLICABLE",
                 "verification_method": None, "value": None,
                 "source_ref": "PAYOFF", "permission_ref": "PAYOFF"}
        _check_fields({"payoff_definition": field}, {"payoff_definition"}, "fields", issues,
                      {"PAYOFF": {"permission_ref": "PAYOFF"}},
                      {"PAYOFF": {"internal_calculation": "ALLOWED"}}, {})
        self.assertIn("CONTRACT_INCOMPLETE", [issue.code for issue in issues])

    def test_empty_contract_cannot_be_marked_complete(self):
        result = validate_contract_draft({}, {}, self.catalogs)
        self.assertFalse(result.accepted)
        self.assertIn("CONTRACT_INCOMPLETE", result.codes)
        self.assertTrue(result.missing_paths)

    def test_malformed_leg_returns_decision_instead_of_exception(self):
        result = validate_contract_draft({}, {"legs": [{"position_side": []}]}, self.catalogs)
        self.assertFalse(result.accepted)
        self.assertIn("legs.0.position_side", result.missing_paths)

    def test_malformed_leg_field_name_is_rejected_without_exception(self):
        result = validate_contract_draft({}, {"legs": [{"fields": {1: {}}}]}, self.catalogs)
        self.assertFalse(result.accepted)
        self.assertIn("legs.0.fields.invalid_field_name", result.missing_paths)

    def test_empty_bundle_cannot_enter_derivreport(self):
        result = validate_report_handoff({}, {}, self.catalogs)
        self.assertFalse(result.accepted)
        self.assertIn("REPORT_HANDOFF_REJECTED", result.codes)
        self.assertIn("STALE_GENERATION", result.codes)

    def test_missing_recommendation_for_an_exposure_is_rejected(self):
        product_code = next(iter(self.catalogs.products))
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "INPUT", "risk_path_id": "PATH"}]},
            {"exposure_assessments": [{"assessment_id": "ASSESSMENT",
                                       "exposure_input_id": "INPUT", "risk_path_id": "PATH",
                                       "status": "DETERMINED", "exposure_ids": [product_code]}],
             "exposures": [{"exposure_id": product_code,
                            "exposure_input_ids": ["INPUT"], "risk_path_id": "PATH"}],
             "recommendations": []},
            self.catalogs,
        )
        self.assertIn("recommendations.exposure_coverage",
                      [issue.path for issue in result.issues])

    def test_derived_exposure_recommendation_covers_output_not_raw_input(self):
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "INPUT", "risk_path_id": "PATH"}]},
            {"exposure_assessments": [{"assessment_id": "ASSESSMENT",
                                       "exposure_input_id": "INPUT", "risk_path_id": "PATH",
                                       "status": "DETERMINED", "exposure_ids": ["DERIVED"]}],
             "exposures": [{"exposure_id": "DERIVED",
                            "exposure_input_ids": ["INPUT"], "risk_path_id": "PATH"}],
             "recommendations": [{"exposure_id": "DERIVED",
                                  "branch_status": "QUALITATIVE_ONLY", "reason": "GAP",
                                  "selected_contract_draft_ids": [], "model_run_ids": [],
                                  "analysis_result_ids": []}]},
            self.catalogs,
        )
        paths = [issue.path for issue in result.issues]
        self.assertNotIn("recommendations.exposure_coverage", paths)
        self.assertNotIn("exposure_assessments.coverage", paths)

    def test_unresolved_raw_group_needs_no_fabricated_exposure_or_recommendation(self):
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "INPUT", "risk_path_id": "PATH"}]},
            {"exposure_assessments": [{"assessment_id": "ASSESSMENT",
                                       "exposure_input_id": "INPUT", "risk_path_id": "PATH",
                                       "status": "INPUT_GAP", "exposure_ids": []}],
             "exposures": [], "recommendations": []},
            self.catalogs,
        )
        paths = [issue.path for issue in result.issues]
        self.assertNotIn("recommendations.exposure_coverage", paths)
        self.assertNotIn("exposure_assessments.coverage", paths)

    def test_input_gap_assessment_needs_a_field_path(self):
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "INPUT", "risk_path_id": "PATH"}]},
            {"exposure_assessments": [{"assessment_id": "ASSESSMENT",
                                       "exposure_input_id": "INPUT", "risk_path_id": "PATH",
                                       "status": "INPUT_GAP", "exposure_ids": [],
                                       "data_gap_paths": []}],
             "exposures": [], "recommendations": []},
            self.catalogs,
        )
        self.assertIn("exposure_assessments.0.data_gap_paths",
                      [issue.path for issue in result.issues])

    def test_input_gap_path_must_resolve_to_an_anchored_gap_record(self):
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "INPUT", "risk_path_id": "PATH"}]},
            {"exposure_assessments": [{"assessment_id": "ASSESSMENT",
                                       "exposure_input_id": "INPUT", "risk_path_id": "PATH",
                                       "status": "INPUT_GAP", "exposure_ids": [],
                                       "data_gap_paths": ["business_legs.quantity_schedule"]}],
             "exposures": [], "recommendations": [], "data_gaps": [],
             "supplement_requests": []},
            self.catalogs,
        )
        self.assertIn("exposure_assessments.0.data_gap_paths",
                      [issue.path for issue in result.issues])

    def test_orphan_derived_exposure_is_rejected(self):
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "INPUT", "risk_path_id": "PATH"}]},
            {"exposure_assessments": [{"assessment_id": "ASSESSMENT",
                                       "exposure_input_id": "INPUT", "risk_path_id": "PATH",
                                       "status": "DETERMINED", "exposure_ids": []}],
             "exposures": [{"exposure_id": "DERIVED",
                            "exposure_input_ids": ["MISSING"], "risk_path_id": "PATH"}],
             "recommendations": []},
            self.catalogs,
        )
        self.assertIn("exposures.0.exposure_input_ids",
                      [issue.path for issue in result.issues])

    def test_assessment_cannot_claim_exposure_from_another_raw_group(self):
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "FIRST", "risk_path_id": "PATH"},
                                 {"exposure_input_id": "SECOND", "risk_path_id": "PATH"}]},
            {"exposure_assessments": [{"assessment_id": "A1", "exposure_input_id": "FIRST",
                                       "risk_path_id": "PATH", "status": "DETERMINED",
                                       "exposure_ids": ["DERIVED"]},
                                      {"assessment_id": "A2", "exposure_input_id": "SECOND",
                                       "risk_path_id": "PATH", "status": "INPUT_GAP",
                                       "exposure_ids": []}],
             "exposures": [{"exposure_id": "DERIVED",
                            "exposure_input_ids": ["SECOND"], "risk_path_id": "PATH"}],
             "recommendations": [{"exposure_id": "DERIVED", "branch_status": "QUALITATIVE_ONLY",
                                  "reason": "GAP", "selected_contract_draft_ids": [],
                                  "model_run_ids": [], "analysis_result_ids": []}]},
            self.catalogs,
        )
        self.assertIn("exposure_assessments.0.exposure_ids",
                      [issue.path for issue in result.issues])

    def test_derived_exposure_cannot_change_source_commodity(self):
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "INPUT", "risk_path_id": "PATH",
                                  "commodity_id": "COPPER"}]},
            {"exposure_assessments": [{"assessment_id": "ASSESSMENT",
                                       "exposure_input_id": "INPUT", "risk_path_id": "PATH",
                                       "status": "DETERMINED", "exposure_ids": ["DERIVED"]}],
             "exposures": [{"exposure_id": "DERIVED", "exposure_input_ids": ["INPUT"],
                            "risk_path_id": "PATH", "commodity_id": "OIL"}],
             "recommendations": [{"exposure_id": "DERIVED", "branch_status": "QUALITATIVE_ONLY",
                                  "reason": "GAP", "selected_contract_draft_ids": [],
                                  "model_run_ids": [], "analysis_result_ids": []}]},
            self.catalogs,
        )
        self.assertIn("exposures.0.exposure_input_ids",
                      [issue.path for issue in result.issues])

    def test_derived_exposure_cannot_include_unresolved_raw_group(self):
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "FIRST", "risk_path_id": "PATH"},
                                 {"exposure_input_id": "SECOND", "risk_path_id": "PATH"}]},
            {"exposure_assessments": [{"assessment_id": "A1", "exposure_input_id": "FIRST",
                                       "risk_path_id": "PATH", "status": "DETERMINED",
                                       "exposure_ids": ["DERIVED"]},
                                      {"assessment_id": "A2", "exposure_input_id": "SECOND",
                                       "risk_path_id": "PATH", "status": "INPUT_GAP",
                                       "exposure_ids": [], "data_gap_paths": ["quantity"]}],
             "exposures": [{"exposure_id": "DERIVED",
                            "exposure_input_ids": ["FIRST", "SECOND"],
                            "risk_path_id": "PATH"}],
             "recommendations": [{"exposure_id": "DERIVED", "branch_status": "QUALITATIVE_ONLY",
                                  "reason": "GAP", "selected_contract_draft_ids": [],
                                  "model_run_ids": [], "analysis_result_ids": []}],
             "data_gaps": [{"field_path": "quantity", "exposure_input_id": "SECOND",
                            "risk_path_id": "PATH"}]},
            self.catalogs,
        )
        self.assertIn("exposures.0.exposure_input_ids",
                      [issue.path for issue in result.issues])

    def test_duplicate_assessment_for_raw_group_is_rejected(self):
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "INPUT", "risk_path_id": "PATH"}]},
            {"exposure_assessments": [{"assessment_id": "A1", "exposure_input_id": "INPUT",
                                       "risk_path_id": "PATH", "status": "INPUT_GAP",
                                       "exposure_ids": []},
                                      {"assessment_id": "A2", "exposure_input_id": "INPUT",
                                       "risk_path_id": "PATH", "status": "INPUT_GAP",
                                       "exposure_ids": []}],
             "exposures": [], "recommendations": []},
            self.catalogs,
        )
        self.assertIn("exposure_assessments.coverage",
                      [issue.path for issue in result.issues])

    def test_non_quantified_branch_cannot_reference_unchecked_numbers(self):
        product_code = next(iter(self.catalogs.products))
        result = validate_report_handoff(
            {"exposure_inputs": [{"exposure_input_id": "INPUT", "risk_path_id": "PATH"}]},
            {"exposure_assessments": [{"assessment_id": "ASSESSMENT",
                                       "exposure_input_id": "INPUT", "risk_path_id": "PATH",
                                       "status": "DETERMINED", "exposure_ids": [product_code]}],
             "exposures": [{"exposure_id": product_code,
                            "exposure_input_ids": ["INPUT"], "risk_path_id": "PATH"}],
             "recommendations": [{"exposure_id": product_code,
                                  "branch_status": "QUALITATIVE_ONLY",
                                  "reason": product_code,
                                  "selected_contract_draft_ids": [],
                                  "model_run_ids": [product_code],
                                  "analysis_result_ids": []}]},
            self.catalogs,
        )
        self.assertIn("recommendations.0.unchecked_result_refs",
                      [issue.path for issue in result.issues])

    def test_unbounded_metric_integer_is_rejected_without_exception(self):
        self.assertFalse(_finite_number(10 ** 1000))


if __name__ == "__main__":
    unittest.main()
