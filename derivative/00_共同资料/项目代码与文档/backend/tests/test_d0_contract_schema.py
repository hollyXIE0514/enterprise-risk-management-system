"""Executable structural checks for the D0 draft Agent bundle contract."""

import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "docs/d0/agent-bundles.v1.schema.json").read_text(encoding="utf-8"))
EXAMPLE = json.loads((ROOT / "docs/d0/examples/qualitative-case-bundle.json").read_text(encoding="utf-8"))
STEPS = ("business_link", "exposure_direction", "transmission", "business_impact")


class D0ContractSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Draft202012Validator.check_schema(SCHEMA)
        cls.validator = Draft202012Validator(SCHEMA, format_checker=FormatChecker())

    def assert_invalid(self, bundle):
        self.assertTrue(list(self.validator.iter_errors(bundle)), "invalid risk path was accepted")

    def test_synthetic_qualitative_bundle_is_structurally_valid(self):
        self.assertEqual(list(self.validator.iter_errors(EXAMPLE)), [])

    def test_direct_source_requires_reference_on_every_step(self):
        for step_name in STEPS:
            with self.subTest(step=step_name):
                bundle = copy.deepcopy(EXAMPLE)
                step = bundle["risk_paths"][0][step_name]
                step["support_type"] = "DIRECT_SOURCE"
                step["reference_ids"] = []
                self.assert_invalid(bundle)

    def test_user_provided_requires_reference_on_every_step(self):
        for step_name in STEPS:
            with self.subTest(step=step_name):
                bundle = copy.deepcopy(EXAMPLE)
                step = bundle["risk_paths"][0][step_name]
                step["support_type"] = "USER_PROVIDED"
                step["reference_ids"] = []
                self.assert_invalid(bundle)

    def test_conditional_inference_requires_premise_and_unknown_on_every_step(self):
        for step_name in STEPS:
            for missing in ("inference_conditions", "unknown_conditions"):
                for variant in ("absent", "empty"):
                    with self.subTest(step=step_name, field=missing, variant=variant):
                        bundle = copy.deepcopy(EXAMPLE)
                        step = bundle["risk_paths"][0][step_name]
                        step["support_type"] = "CONDITIONAL_INFERENCE"
                        step["inference_conditions"] = ["合成前提"]
                        step["unknown_conditions"] = ["合成未知"]
                        if variant == "absent":
                            step.pop(missing)
                        else:
                            step[missing] = []
                        self.assert_invalid(bundle)


if __name__ == "__main__":
    unittest.main()
