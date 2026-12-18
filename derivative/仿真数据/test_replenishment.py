"""A missing synthetic quantity is resubmitted as a new bound generation."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from app.derivative.data_requirements import check_replacement_generation
from app.derivative.schema_validation import load_bundle_schema, validate_schema
from futures_vertical import run_futures_vertical
from replenishment import build_gap_fixture, build_gap_output, build_replacement_fixture, identity


class ReplenishmentTests(unittest.TestCase):
    def test_gap_request_and_new_generation_recompute(self):
        gap_fixture = build_gap_fixture()
        gap = build_gap_output(gap_fixture)
        self.assertTrue(validate_schema(gap, load_bundle_schema()).accepted)
        self.assertEqual(gap["exposures"], [])
        self.assertEqual(gap["supplement_requests"][0]["base_generation_id"],
                         "SYN_COMPLETE_GENERATION_001")
        replacement = build_replacement_fixture(gap_fixture)
        decision = check_replacement_generation(
            identity(gap_fixture["input_bundle"]), identity(replacement["input_bundle"]))
        self.assertTrue(decision.accepted, decision.issues)
        self.assertNotEqual(gap["input_hash"], replacement["input_bundle"]["input_hash"])
        result = run_futures_vertical(replacement)
        self.assertEqual(result["status"], "TEST_ONLY_CALCULATED", result)
        self.assertEqual(result["generation_id"], "SYN_COMPLETE_GENERATION_002")
        self.assertEqual(result["residual_tonnes"], 40)

    def test_old_case_generation_cannot_be_reused(self):
        replacement = build_replacement_fixture(build_gap_fixture())
        replacement["risk_case_bundle"]["generation_id"] = "SYN_COMPLETE_GENERATION_001"
        self.assertEqual(run_futures_vertical(replacement)["status"], "INPUT_REJECTED")


if __name__ == "__main__":
    unittest.main()
