"""Version and ID invariants only; no invented RiskCase input bundle."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.data_requirements import (
    DataNeed,
    build_supplement_requests,
    check_replacement_generation,
    required_catalog_fields,
)
from app.derivative.gates import load_gate_catalogs
from app.derivative.input_acceptance import InputIdentity


def identity(version, generation, digest):
    return InputIdentity("bundle", "task", "company", "case",
                         "2030-01-01T00:00:00+08:00", generation, version, digest)


class DataRequirementTests(unittest.TestCase):
    def test_static_product_fields_and_unknown_product(self):
        fields = required_catalog_fields("COMMODITY_LINEAR", load_gate_catalogs())
        self.assertIn("fixing_schedule", fields.term_fields)
        self.assertIn("forward_curve", fields.market_fields)
        self.assertEqual(fields.seasoned_fields, ())
        with self.assertRaises(ValueError):
            required_catalog_fields("invented_product", load_gate_catalogs())

    def test_supplement_keeps_exact_base_and_upstream_locator(self):
        base = identity(1, "generation-1", "a" * 64)
        need = DataNeed("exposure_inputs[0].business_legs[0].quantity_schedule",
                        "MISSING", "EXPOSURE", "internal_calculation",
                        "month-1", "tonne", exposure_input_id="raw-1",
                        risk_path_id="risk-1")
        first = build_supplement_requests(base, (need,))
        second = build_supplement_requests(base, (need,))
        self.assertEqual(first, second)
        self.assertEqual(first[0]["base_generation_id"], "generation-1")
        self.assertEqual(first[0]["base_input_hash"], "a" * 64)
        self.assertEqual(first[0]["exposure_input_id"], "raw-1")

    def test_missing_locator_and_duplicate_need_rejected(self):
        base = identity(1, "generation-1", "a" * 64)
        need = DataNeed("field", "MISSING", "VALUATION", "internal_calculation",
                        "period", None)
        with self.assertRaises(ValueError):
            build_supplement_requests(base, (need,))
        located = need.__class__("field", "MISSING", "VALUATION",
                                 "internal_calculation", "period", None,
                                 term_id="term")
        with self.assertRaises(ValueError):
            build_supplement_requests(base, (located, located))

    def test_replacement_must_advance_generation_version_and_hash(self):
        old = identity(1, "g1", "a" * 64)
        new = identity(2, "g2", "b" * 64)
        self.assertTrue(check_replacement_generation(old, new).accepted)
        self.assertFalse(check_replacement_generation(
            old, identity(2, "g1", "b" * 64)).accepted)
        self.assertFalse(check_replacement_generation(
            old, identity(1, "g2", "b" * 64)).accepted)


if __name__ == "__main__":
    unittest.main()
