"""Static route-condition coverage without enterprise or market fixtures."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.gates import load_gate_catalogs
from app.derivative.route_conditions import CONDITION_REGISTRY, check_route_conditions


class DerivativeRouteConditionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogs = load_gate_catalogs()

    def test_every_catalog_condition_has_an_explicit_code_status(self):
        conditions = {name for route in self.catalogs.routes.values()
                      for name in route["conditions"]}
        self.assertEqual(conditions, set(CONDITION_REGISTRY))
        self.assertEqual(sum(check is not None for check in CONDITION_REGISTRY.values()), 5)

    def test_missing_verified_terms_cannot_satisfy_route_conditions(self):
        route = self.catalogs.routes["FUTURES_EUROPEAN_BLACK76"]
        result = check_route_conditions(route, {}, ())
        self.assertFalse(result.accepted)
        self.assertIn("APPLICABILITY_CHECK_UNAVAILABLE", result.codes)

    def test_malformed_term_collection_is_rejected(self):
        result = check_route_conditions(
            {"conditions": ["one_european_vanilla_leg"]}, {}, None,
        )
        self.assertFalse(result.accepted)
        self.assertIn("APPLICABILITY_CHECK_UNAVAILABLE", result.codes)

    def test_checked_style_without_riskcase_source_cannot_pass(self):
        term = {"product_code": "VANILLA_OPTION",
                "fields": {"exercise_rule": {"value": {"style": "EUROPEAN"},
                                            "field_status": "PUBLIC_CORROBORATED",
                                            "verification_status": "CHECKED"}}}
        result = check_route_conditions(
            {"conditions": ["one_european_vanilla_leg"]}, {}, (term,),
        )
        self.assertFalse(result.accepted)
        self.assertIn("APPLICABILITY_CHECK_UNAVAILABLE", result.codes)

    def test_verified_structure_requires_riskcase_producer(self):
        term = {
            "term_id": "TERM", "term_version": "VERSION",
            "product_code": "VANILLA_OPTION",
            "source_ref": "SOURCE", "permission_ref": "PERMISSION",
            "fields": {"exercise_rule": {
                "value": {"style": "EUROPEAN"},
                "field_status": "PUBLIC_CORROBORATED",
                "verification_status": "CHECKED",
                "source_ref": "SOURCE", "permission_ref": "PERMISSION",
            }},
        }
        bundle = {
            "kind": "DerivativeInputBundle", "producer_node": "RISKCASE",
            "terms_catalog": [term],
            "source_refs": [{"source_record_id": "SOURCE", "permission_ref": "PERMISSION"}],
            "permission_records": [{"permission_id": "PERMISSION",
                                    "internal_calculation": "ALLOWED"}],
        }
        route = {"conditions": ["one_european_vanilla_leg"]}
        proposal = {"term_ids": ["TERM"]}
        self.assertTrue(check_route_conditions(route, proposal, (term,), bundle).accepted)
        bundle["producer_node"] = "OTHER"
        result = check_route_conditions(route, proposal, (term,), bundle)
        self.assertFalse(result.accepted)
        self.assertIn("APPLICABILITY_CHECK_UNAVAILABLE", result.codes)

    def test_route_terms_must_match_model_proposal_refs(self):
        term = {"term_id": "TERM", "term_version": "VERSION",
                "source_ref": "SOURCE", "permission_ref": "PERMISSION"}
        bundle = {
            "kind": "DerivativeInputBundle", "producer_node": "RISKCASE",
            "terms_catalog": [term],
            "source_refs": [{"source_record_id": "SOURCE", "permission_ref": "PERMISSION"}],
            "permission_records": [{"permission_id": "PERMISSION",
                                    "internal_calculation": "ALLOWED"}],
        }
        result = check_route_conditions(
            {"conditions": ["monte_carlo_only_when_no_early_exercise"]},
            {"term_ids": ["ANOTHER"], "numerical_method_id": "ANALYTIC"},
            (term,), bundle,
        )
        self.assertFalse(result.accepted)
        self.assertIn("APPLICABILITY_CHECK_UNAVAILABLE", result.codes)


if __name__ == "__main__":
    unittest.main()
