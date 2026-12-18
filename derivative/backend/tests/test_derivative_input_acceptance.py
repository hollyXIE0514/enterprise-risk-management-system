"""Structural identity and rights gates; no RiskCase package or market fixture."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.input_acceptance import (
    InputIdentity,
    accept_input_bundle,
    check_field_claim,
    check_typed_claim,
    check_input_bundle_metadata,
    check_input_identity,
)


HASH = "a" * 64


class InputAcceptanceTests(unittest.TestCase):
    def test_identity_rejects_stale_generation_and_bad_hash(self):
        identity = InputIdentity("bundle", "task", "company", "case",
                                 "2030-01-01T00:00:00+08:00", "generation", 1, HASH)
        self.assertTrue(check_input_identity(identity).accepted)
        self.assertFalse(check_input_identity(
            identity, expected_generation_id="new-generation").accepted)
        self.assertFalse(check_input_identity(identity.__class__(
            "bundle", "task", "company", "case",
            "2030-01-01T00:00:00+08:00", "generation", 1, "bad")).accepted)

    def test_unknown_field_must_not_hold_value(self):
        claim = {"field_status": "UNKNOWN", "value": 1}
        self.assertFalse(check_field_claim(claim, {}, {},
                                           "2030-01-01T00:00:00+08:00").accepted)

    def test_known_field_needs_sourced_calculation_permission_and_past_time(self):
        claim = {"field_status": "PUBLIC_CORROBORATED", "value_type": "NUMBER",
                 "value": 1, "verification_status": "CHECKED",
                 "verification_method": "evidence",
                 "source_ref": "source", "permission_ref": "permission",
                 "observed_at": "2030-01-01T00:00:00+08:00"}
        sources = {"source": {"permission_ref": "permission"}}
        rights = {"permission": {"internal_calculation": "ALLOWED"}}
        self.assertTrue(check_field_claim(claim, sources, rights,
                                          "2030-01-01T00:00:00+08:00").accepted)
        self.assertFalse(check_field_claim(claim, sources,
                                           {"permission": {"internal_calculation": "UNKNOWN"}},
                                           "2030-01-01T00:00:00+08:00").accepted)
        self.assertFalse(check_field_claim(claim, sources, rights,
                                           "2029-12-31T00:00:00+08:00").accepted)
        claim["valid_from"] = "2030-01-02T00:00:00+08:00"
        claim["valid_to"] = "2030-01-01T00:00:00+08:00"
        self.assertIn("FIELD_VALIDITY_INVALID", check_field_claim(
            claim, sources, rights, "2030-01-01T00:00:00+08:00").codes)

    def test_field_rejects_bad_dates_unavailable_sources_and_nonfinite_numbers(self):
        claim = {"field_status": "PUBLIC_CORROBORATED", "value_type": "DATE",
                 "value": "not-a-date", "verification_status": "CHECKED",
                 "verification_method": "evidence",
                 "source_ref": "source", "permission_ref": "permission",
                 "observed_at": "2030-01-01T00:00:00+08:00"}
        sources = {"source": {"permission_ref": "permission",
                              "obtained_at": "2030-01-02T00:00:00+08:00"}}
        rights = {"permission": {"internal_calculation": "ALLOWED"}}
        decision = check_field_claim(claim, sources, rights,
                                     "2030-01-01T00:00:00+08:00")
        self.assertIn("FIELD_INVALID", decision.codes)
        self.assertIn("LOOKAHEAD_SOURCE", decision.codes)
        claim["value_type"] = "NUMBER"
        claim["value"] = 10 ** 1000
        self.assertFalse(check_field_claim(claim, sources, rights,
                                           "2030-01-01T00:00:00+08:00").accepted)

    def test_empty_bundle_and_duplicate_source_ids_fail_closed(self):
        self.assertFalse(check_input_bundle_metadata({}).accepted)
        self.assertIn("SCHEMA_REQUIRED", accept_input_bundle({}).codes)
        decision = check_input_bundle_metadata({"source_refs": [
            {"source_record_id": "same"}, {"source_record_id": "same"}]})
        self.assertIn("DUPLICATE_REFERENCE", decision.codes)

    def test_typed_formula_claim_rejects_free_text(self):
        claim = {"field_status": "PUBLIC_CORROBORATED", "value_type": "OBJECT",
                 "value": {"text": "formula in prose"},
                 "verification_status": "CHECKED", "verification_method": "evidence",
                 "source_ref": "source", "permission_ref": "permission",
                 "observed_at": "2030-01-01T00:00:00+08:00"}
        decision = check_typed_claim(
            "price_formula", claim, {"source": {"permission_ref": "permission"}},
            {"permission": {"internal_calculation": "ALLOWED"}},
            "2030-01-01T00:00:00+08:00")
        self.assertIn("OBJECT_SHAPE_INVALID", decision.codes)


if __name__ == "__main__":
    unittest.main()
