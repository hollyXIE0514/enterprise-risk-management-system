"""Validate the frozen repository schema without a fabricated RiskCase case."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.schema_validation import load_bundle_schema, validate_schema


class SchemaValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = load_bundle_schema()

    def test_empty_input_is_not_a_bundle(self):
        self.assertFalse(validate_schema({}, self.schema).accepted)

    def test_hash_and_unknown_field_component(self):
        hash_schema = {"$ref": "#/$defs/Hash"}
        self.assertTrue(validate_schema("a" * 64, self.schema,
                                        subschema=hash_schema).accepted)
        self.assertFalse(validate_schema("not-a-hash", self.schema,
                                         subschema=hash_schema).accepted)
        unknown = {"value": None, "value_type": "NUMBER", "unit": None,
                   "currency": None, "observed_at": None, "valid_from": None,
                   "valid_to": None, "source_ref": None,
                   "verification_method": None, "verification_status": "PENDING",
                   "field_status": "UNKNOWN", "permission_ref": None}
        self.assertTrue(validate_schema(unknown, self.schema,
                                        subschema={"$ref": "#/$defs/Field"}).accepted)
        unknown["value"] = 1
        self.assertFalse(validate_schema(unknown, self.schema,
                                         subschema={"$ref": "#/$defs/Field"}).accepted)

    def test_unsupported_schema_keyword_rejected(self):
        with self.assertRaises(ValueError):
            validate_schema({}, self.schema, subschema={"unevaluatedProperties": False})


if __name__ == "__main__":
    unittest.main()
