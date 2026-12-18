"""Behavior checks for test-only Derivative fixture generation."""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.derivative.input_acceptance import accept_input_bundle
from simulate import (build_fixture, build_negative_fixtures, build_negative_reports,
                      validation_projection, verify_fixture)


class SimulationTests(unittest.TestCase):
    def test_synthetic_values_never_claim_public_evidence(self):
        fixture = build_fixture()
        bundle = fixture["input_bundle"]
        self.assertEqual(fixture["manifest"]["classification"], "SYNTHETIC_TEST_ONLY")
        quantity = bundle["exposure_inputs"][0]["business_legs"][0]["fields"]["quantity_schedule"]
        self.assertEqual(quantity["field_status"], "SYNTHETIC_TEST_ONLY")
        self.assertEqual(quantity["value"]["rows"][0]["quantity"], 100)
        self.assertEqual(bundle["company_id"], "SYNTHETIC_COMPANY_001")
        self.assertEqual(build_fixture(), fixture)

    def test_projection_passes_existing_input_gate_without_mutating_original(self):
        fixture = build_fixture()
        original = copy.deepcopy(fixture)
        projected = validation_projection(fixture)
        self.assertTrue(accept_input_bundle(projected).accepted)
        self.assertEqual(fixture, original)
        self.assertEqual(projected["exposure_inputs"][0]["business_legs"][0]
                         ["fields"]["quantity_schedule"]["field_status"],
                         "USER_PROVIDED_UNCORROBORATED")
        self.assertFalse(accept_input_bundle(fixture["input_bundle"]).accepted)

    def test_independent_quantity_and_price_checks(self):
        report = verify_fixture(build_fixture())
        self.assertEqual(report["checks"]["pre_net_unfixed_tonnes"], 80)
        self.assertAlmostEqual(report["checks"]["atm_call_price_cny_per_tonne"],
                               5524.45, delta=0.01)
        self.assertEqual(report["status"], "PARTIAL_SIMULATION_VERIFIED")
        self.assertAlmostEqual(report["checks"]["stress_baseline_cny"], -11_600_000)
        self.assertAlmostEqual(report["checks"]["stress_adopted_cny"],
                               -10_441_956.305929, delta=0.01)

    def test_missing_quantity_stops_quantity_calculation(self):
        fixture = build_fixture()
        leg = fixture["input_bundle"]["exposure_inputs"][0]["business_legs"][0]
        leg["fields"]["quantity_schedule"]["value"] = None
        leg["fields"]["quantity_schedule"]["field_status"] = "UNKNOWN"
        report = verify_fixture(fixture)
        self.assertIn("TOTAL_QUANTITY_UNKNOWN", report["issues"])
        self.assertNotIn("pre_net_unfixed_tonnes", report["checks"])

    def test_permission_denial_stops_input_acceptance(self):
        fixture = build_fixture()
        fixture["input_bundle"]["permission_records"][0]["internal_calculation"] = "DENIED"
        report = verify_fixture(fixture)
        self.assertIn("SOURCE_PERMISSION_GAP", report["issues"])
        self.assertNotIn("atm_call_price_cny_per_tonne", report["checks"])

    def test_newer_than_as_of_market_quote_stops_input_acceptance(self):
        fixture = build_fixture()
        fixture["input_bundle"]["market_snapshots"][0]["observed_at"] = "2030-01-02T00:00:00+08:00"
        report = verify_fixture(fixture)
        self.assertIn("LOOKAHEAD_FIELD", report["issues"])

    def test_missing_volatility_suspends_option_valuation(self):
        fixture = build_fixture()
        field = fixture["input_bundle"]["market_snapshots"][0]["quotes"][1]
        field = field["fields"]["price_or_volatility"]
        field["value"] = None
        field["field_status"] = "UNKNOWN"
        report = verify_fixture(fixture)
        self.assertEqual(report["status"], "VALUATION_SUSPENDED")
        self.assertIn("VOLATILITY_UNKNOWN", report["issues"])

    def test_missing_payoff_definition_suspends_option_valuation(self):
        fixture = build_fixture()
        field = fixture["input_bundle"]["terms_catalog"][0]["fields"]["payoff_definition"]
        field["value"] = None
        field["field_status"] = "UNKNOWN"
        report = verify_fixture(fixture)
        self.assertEqual(report["status"], "VALUATION_SUSPENDED")
        self.assertIn("PAYOFF_DEFINITION_UNKNOWN", report["issues"])
        self.assertNotIn("atm_call_price_cny_per_tonne", report["checks"])

    def test_missing_strike_suspends_option_valuation(self):
        fixture = build_fixture()
        field = fixture["input_bundle"]["terms_catalog"][0]["fields"]["strike"]
        field["value"] = None
        field["field_status"] = "UNKNOWN"
        report = verify_fixture(fixture)
        self.assertEqual(report["status"], "VALUATION_SUSPENDED")
        self.assertIn("STRIKE_UNKNOWN", report["issues"])

    def test_stale_generation_rejected_before_computation(self):
        fixture = build_fixture()
        report = verify_fixture(fixture, expected_generation_id="SYN_GENERATION_002")
        self.assertEqual(report["status"], "INPUT_REJECTED")
        self.assertNotIn("pre_net_unfixed_tonnes", report["checks"])

    def test_mixed_quote_observation_times_stop_pricing(self):
        fixture = build_fixture()
        fixture["input_bundle"]["market_snapshots"][0]["quotes"][1]["fields"][
            "price_or_volatility"]["observed_at"] = "2029-12-30T16:00:00+08:00"
        report = verify_fixture(fixture)
        self.assertIn("MARKET_TIME_MISMATCH", report["issues"])
        self.assertNotIn("atm_call_price_cny_per_tonne", report["checks"])

    def test_conflicting_risk_direction_stops_scenario(self):
        fixture = build_fixture()
        fixture["risk_case_context"]["adverse_price_direction"] = "DOWN"
        report = verify_fixture(fixture)
        self.assertIn("DIRECTION_CONFLICT", report["issues"])
        self.assertNotIn("stress_adopted_cny", report["checks"])

    def test_negative_report_names_each_expected_stop(self):
        reports = build_negative_reports()
        self.assertEqual(reports["missing_quantity"]["status"], "INPUT_GAP")
        self.assertEqual(reports["permission_denied"]["status"], "INPUT_REJECTED")
        self.assertEqual(reports["missing_volatility"]["status"], "VALUATION_SUSPENDED")
        self.assertEqual(reports["direction_conflict"]["status"], "DIRECTION_CONFLICT")

    def test_negative_inputs_are_separate_reusable_synthetic_fixtures(self):
        baseline = build_fixture()
        fixtures = build_negative_fixtures()
        self.assertEqual(len(fixtures), 8)
        self.assertTrue(all(item["manifest"]["classification"] ==
                            "SYNTHETIC_TEST_ONLY" for item in fixtures.values()))
        self.assertEqual(build_fixture(), baseline)
        self.assertEqual(fixtures["missing_quantity"]["input_bundle"]
                         ["exposure_inputs"][0]["business_legs"][0]["fields"]
                         ["quantity_schedule"]["field_status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
