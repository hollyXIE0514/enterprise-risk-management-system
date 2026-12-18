"""Unknown synthetic business quantity requests an exact new generation."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from app.derivative.bundle_output import prepare_input_gap_bundle
from app.derivative.data_requirements import DataNeed
from app.derivative.exposure_assessment import assess_affine_exposure
from app.derivative.schema_validation import load_bundle_schema, validate_schema
from enterprise_case import build_enterprise_case
from simulate import validation_projection


class GapBundleTests(unittest.TestCase):
    def test_unknown_quantity_produces_no_exposure_and_version_bound_request(self):
        fixture = build_enterprise_case()
        claim = fixture["input_bundle"]["exposure_inputs"][0]["business_legs"][0]["fields"]["quantity_schedule"]
        claim["value"] = None
        claim["field_status"] = "UNKNOWN"
        projected = validation_projection(fixture)
        assessment = assess_affine_exposure(
            projected, reference_id="SYN_FUTURE_PRICE", underlying_ref="SYN_FUTURE_001")
        self.assertEqual(assessment.status, "INPUT_GAP")
        group = projected["exposure_inputs"][0]
        need = DataNeed(
            "exposure_inputs[0].business_legs[0].fields.quantity_schedule",
            "QUANTITY_UNKNOWN", "EXPOSURE", "internal_calculation",
            "2030-07", "tonne", exposure_input_id=group["exposure_input_id"],
            risk_path_id=group["risk_path_id"])
        result = prepare_input_gap_bundle(projected, assessment, needs=(need,))
        decision = validate_schema(result, load_bundle_schema())
        self.assertTrue(decision.accepted, decision.issues[:6])
        self.assertEqual(result["exposure_assessments"][0]["status"], "INPUT_GAP")
        self.assertEqual(result["exposures"], [])
        self.assertEqual(result["model_runs"], [])
        self.assertEqual(result["supplement_requests"][0]["base_input_hash"],
                         projected["input_hash"])
        self.assertEqual(result["data_gaps"][0]["field_path"], need.field_path)


if __name__ == "__main__":
    unittest.main()
