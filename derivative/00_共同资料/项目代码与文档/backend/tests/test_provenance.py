import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.provenance import FieldValue, enterprise_quantification_allowed  # noqa: E402


class ProvenanceTests(unittest.TestCase):
    def test_demo_assumption_cannot_be_publicly_corroborated(self):
        with self.assertRaises(ValueError):
            FieldValue(2000, "吨/月", "DEMO_ASSUMPTION", "PUBLIC_CORROBORATED", "fixture-v1")

    def test_demo_assumption_keeps_demo_label(self):
        item = FieldValue(2000, "吨/月", "DEMO_ASSUMPTION", "UNKNOWN", "fixture-v1")
        self.assertFalse(enterprise_quantification_allowed([item]))

    def test_checked_public_fields_can_qualify(self):
        item = FieldValue(2000, "吨/月", "PUBLIC_SOURCE", "PUBLIC_CORROBORATED", "source-v1")
        self.assertTrue(enterprise_quantification_allowed([item]))

    def test_user_supplied_field_can_qualify_conditionally(self):
        item = FieldValue(2000, "吨/月", "USER_PROVIDED", "USER_PROVIDED_UNCORROBORATED", "input-v1")
        self.assertTrue(enterprise_quantification_allowed([item]))


if __name__ == "__main__":
    unittest.main()
