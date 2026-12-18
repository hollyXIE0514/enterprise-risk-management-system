"""Catalog IDs and permission projection only; no LLM call or case bundle."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.gates import load_gate_catalogs
from app.derivative.proposals import parse_llm_candidates, project_model_fields


class ProposalIntakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogs = load_gate_catalogs()

    def candidate(self):
        return {"proposal_id": "p", "exposure_id": "e",
                "product_code": "COMMODITY_LINEAR", "strategy_term_id": None,
                "term_ids": ["t"], "suitability_reason": "explicit risk rationale",
                "model_proposals": [{
                    "term_ids": ["t"], "pricing_model_id": "deterministic_cashflow",
                    "numerical_method_id": "discounted_cashflow",
                    "applicability_rule_id": "LINEAR_DCF",
                    "assumptions": [], "rationale": "cash-flow identity",
                    "catalog_version": self.catalogs.model_version,
                    "rules_version": self.catalogs.route_version,
                }]}

    def test_known_ids_are_parsed_as_unverified_not_quantified(self):
        parsed = parse_llm_candidates((self.candidate(),), {"e"}, {"t"},
                                      self.catalogs)
        self.assertEqual(parsed[0].status, "UNVERIFIED")
        self.assertEqual(parsed[0].model_proposals[0].route_id, "LINEAR_DCF")

    def test_numeric_claim_unknown_term_and_wrong_route_rejected(self):
        candidate = self.candidate()
        candidate["price"] = 1
        with self.assertRaises(ValueError):
            parse_llm_candidates((candidate,), {"e"}, {"t"}, self.catalogs)
        candidate = self.candidate()
        candidate["term_ids"] = ["invented"]
        with self.assertRaises(ValueError):
            parse_llm_candidates((candidate,), {"e"}, {"t"}, self.catalogs)
        candidate = self.candidate()
        candidate["model_proposals"][0]["applicability_rule_id"] = "FUTURES_EUROPEAN_BLACK76"
        with self.assertRaises(ValueError):
            parse_llm_candidates((candidate,), {"e"}, {"t"}, self.catalogs)

    def test_model_projection_excludes_unknown_or_unlicensed_fields(self):
        claims = {"allowed": {
            "field_status": "PUBLIC_CORROBORATED", "verification_status": "CHECKED",
            "value_type": "NUMBER", "value": 1, "source_ref": "s",
            "verification_method": "evidence",
            "permission_ref": "p", "observed_at": "2030-01-01T00:00:00+08:00"},
            "hidden": {"field_status": "UNKNOWN", "value": None}}
        projected = project_model_fields(
            claims, {"s": {"permission_ref": "p"}},
            {"p": {"model_transfer": "ALLOWED"}},
            "2030-01-01T00:00:00+08:00")
        self.assertEqual(projected, {"allowed": 1})


if __name__ == "__main__":
    unittest.main()
