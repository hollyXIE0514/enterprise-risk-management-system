"""Tests for one complete, test-only Derivative input path."""

import copy
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "backend"))

from app.derivative.input_acceptance import accept_input_bundle
from complete_fixture import (audit_complete_fixture, build_complete_fixture,
                              build_complete_negative_fixtures)
from simulate import validation_projection


def fields_in(value):
    if isinstance(value, dict):
        if "field_status" in value:
            yield value
        for child in value.values():
            yield from fields_in(child)
    elif isinstance(value, list):
        for child in value:
            yield from fields_in(child)


class CompleteFixtureTests(unittest.TestCase):
    def test_selected_path_has_business_market_terms_and_no_unknown_claims(self):
        fixture = build_complete_fixture()
        bundle = fixture["input_bundle"]
        self.assertEqual(fixture["risk_case_bundle"]["kind"], "CaseAnalysisBundle")
        self.assertEqual(fixture["risk_case_bundle"]["company_id"], bundle["company_id"])
        self.assertEqual(len(bundle["exposure_inputs"]), 1)
        self.assertEqual(len(bundle["terms_catalog"]), 1)
        self.assertGreaterEqual(len(bundle["market_snapshots"][0]["quotes"]), 6)
        self.assertGreaterEqual(len(bundle["history_sets"]), 5)
        self.assertTrue(all(field["field_status"] != "UNKNOWN"
                            for field in fields_in(bundle)))
        self.assertEqual(build_complete_fixture(), fixture)

    def test_full_test_input_passes_v2_projection_and_stays_synthetic(self):
        fixture = build_complete_fixture()
        original = copy.deepcopy(fixture)
        self.assertFalse(accept_input_bundle(fixture["input_bundle"]).accepted)
        self.assertTrue(accept_input_bundle(validation_projection(fixture)).accepted)
        self.assertEqual(fixture, original)
        self.assertEqual(audit_complete_fixture(fixture)["status"],
                         "DATA_READY_FOR_SIMULATED_SINGLE_OPTION_PATH")

    def test_history_is_available_before_as_of_and_on_shared_dates(self):
        fixture = build_complete_fixture()
        sets = fixture["input_bundle"]["history_sets"]
        dates = [{row["observed_at"] for row in item["observations"]}
                 for item in sets]
        self.assertTrue(all(day_set == dates[0] for day_set in dates))
        as_of = fixture["input_bundle"]["as_of"]
        self.assertTrue(all(row["observed_at"] <= row["available_at"] <= as_of
                            for item in sets for row in item["observations"]))
        source_time = fixture["input_bundle"]["source_refs"][0]["obtained_at"]
        self.assertTrue(all(row["available_at"] <= source_time
                            for item in sets for row in item["observations"]))

    def test_basis_and_option_transaction_inputs_are_consistent(self):
        fixture = build_complete_fixture()
        bundle = fixture["input_bundle"]
        quotes = {q["quote_id"]: q for q in bundle["market_snapshots"][0]["quotes"]}
        value = lambda name: quotes[name]["fields"]["price_or_volatility"]["value"]
        self.assertEqual(value("SYN_SPOT_PRICE") - value("SYN_FUTURE_PRICE"),
                         value("SYN_BASIS_PRICE"))
        self.assertLess(value("SYN_OPTION_BID"), value("SYN_OPTION_ASK"))
        self.assertGreaterEqual(quotes["SYN_OPTION_ASK"]["fields"]
                                ["quoted_quantity"]["value"], 80)
        self.assertIn("SYN_BASIS_PRICE", str(bundle["exposure_inputs"][0]
                                             ["business_legs"][0]["fields"]
                                             ["price_formula"]["value"]))
        names = {item["history_set_id"] for item in bundle["history_sets"]}
        self.assertIn("SYN_BASIS_HISTORY", names)
        self.assertIn("SYN_OPTION_BID_HISTORY", names)
        self.assertIn("SYN_FEE_HISTORY", names)

    def test_wrong_risk_case_identity_blocks_data_ready_status(self):
        fixture = build_complete_fixture()
        fixture["risk_case_bundle"]["company_id"] = "OTHER_SYNTHETIC_COMPANY"
        report = audit_complete_fixture(fixture)
        self.assertIn("CASE_IDENTITY_MISMATCH", report["issues"])

    def test_missing_strike_blocks_data_ready_status(self):
        fixture = build_complete_fixture()
        strike = fixture["input_bundle"]["terms_catalog"][0]["fields"]["strike"]
        strike["value"] = None
        strike["field_status"] = "UNKNOWN"
        report = audit_complete_fixture(fixture)
        self.assertIn("STRIKE_UNKNOWN", report["issues"])

    def test_out_of_time_history_blocks_data_ready_status(self):
        fixture = build_complete_fixture()
        fixture["input_bundle"]["history_sets"][0]["observations"][0][
            "available_at"] = "2030-01-02T00:00:00+08:00"
        report = audit_complete_fixture(fixture)
        self.assertIn("HISTORY_LOOKAHEAD", report["issues"])

    def test_snapshot_must_match_latest_history(self):
        fixture = build_complete_fixture()
        fixture["input_bundle"]["history_sets"][0]["observations"][-1][
            "value"]["value"] = 99000
        self.assertIn("HISTORY_SNAPSHOT_MISMATCH",
                      audit_complete_fixture(fixture)["issues"])

    def test_underlying_reference_must_match_term(self):
        fixture = build_complete_fixture()
        fixture["input_bundle"]["terms_catalog"][0]["underlying_refs"] = [
            "SYN_WRONG_FUTURE"]
        self.assertIn("UNDERLYING_REFERENCE_MISMATCH",
                      audit_complete_fixture(fixture)["issues"])

    def test_spot_future_basis_must_reconcile(self):
        fixture = build_complete_fixture()
        fixture["input_bundle"]["market_snapshots"][0]["quotes"][3][
            "fields"]["price_or_volatility"]["value"] = 2000
        self.assertIn("BASIS_MISMATCH", audit_complete_fixture(fixture)["issues"])

    def test_inverted_option_spread_is_rejected(self):
        fixture = build_complete_fixture()
        ask = next(q for q in fixture["input_bundle"]["market_snapshots"][0]
                   ["quotes"] if q["quote_id"] == "SYN_OPTION_ASK")
        ask["fields"]["price_or_volatility"]["value"] = 5000
        self.assertIn("BID_ASK_INVERTED", audit_complete_fixture(fixture)["issues"])

    def test_complete_negative_fixtures_each_hit_expected_guard(self):
        variants = build_complete_negative_fixtures()
        expected = {
            "case_identity_mismatch": "CASE_IDENTITY_MISMATCH",
            "strike_unknown": "STRIKE_UNKNOWN",
            "history_lookahead": "HISTORY_LOOKAHEAD",
            "bid_ask_inverted": "BID_ASK_INVERTED",
        }
        self.assertEqual(set(variants), set(expected))
        for name, issue in expected.items():
            self.assertIn(issue, audit_complete_fixture(variants[name])["issues"])


if __name__ == "__main__":
    unittest.main()
