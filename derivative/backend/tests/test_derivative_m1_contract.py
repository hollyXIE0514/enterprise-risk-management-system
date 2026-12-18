"""Structural and cross-reference checks for the M1 patch delivery."""

import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.derivative.schema_validation import load_bundle_schema, validate_schema


PATCH = ROOT / "docs" / "d0" / "m1-patch"
H = "a" * 64
T = "2030-01-01T09:00:00+08:00"
UNKNOWN = dict(value=None, value_type="OBJECT", unit=None, currency=None,
               observed_at=None, valid_from=None, valid_to=None, source_ref=None,
               verification_method=None, verification_status="PENDING",
               field_status="UNKNOWN", permission_ref=None)
MARKET_PATH = "/quotes/0/fields/price_or_volatility"


def checked_ref():
    return dict(role="MARKET_SNAPSHOT", bundle_id="INPUT", bundle_version="2.0.1",
                field_path=MARKET_PATH, source_ref="REF", applicable_period="P",
                unit="CNY/tonne", observed_at=T, available_at=T,
                verification_status="CHECKED", snapshot_id="MARKET")


class M1StructureTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue((PATCH / "agent-bundles.v2.schema.json").is_file(), "M1 patch schema missing")
        self.schema = load_bundle_schema(PATCH)

    def accepts(self, name, value):
        return validate_schema(value, self.schema, subschema={"$ref": f"#/$defs/{name}"}).accepted

    def test_summary_leg_accepts_partial_fields_with_explicit_unknown(self):
        leg = dict(leg_id="SUMMARY", side="PURCHASE", leg_granularity="SUMMARY",
                   summary_basis=dict(scope="REPORTED_AGGREGATE", source_ref="REF"),
                   fields=dict(quantity_schedule=UNKNOWN))
        self.assertTrue(self.accepts("BusinessLeg", leg))
        incomplete = {**leg, "leg_granularity": "DETAILED"}
        self.assertFalse(self.accepts("BusinessLeg", incomplete))
        self.assertFalse(self.accepts("BusinessLeg", {k: v for k, v in leg.items() if k != "summary_basis"}))
        leg["fields"] = {"quantity_schedule": {**UNKNOWN, "value": 0}}
        self.assertFalse(self.accepts("BusinessLeg", leg))

    def test_nine_reference_requirements_and_market_snapshot_id(self):
        ref = checked_ref()
        self.assertTrue(self.accepts("M1InputRef", ref))
        for field in ref:
            with self.subTest(field=field):
                self.assertFalse(self.accepts("M1InputRef", {k: v for k, v in ref.items() if k != field}))

    def test_conflict_requires_detail_and_cannot_publish_exposure_ids(self):
        assessment = dict(assessment_id="CHECK", exposure_input_id="INPUT", risk_path_id="RISK",
                          status="DIRECTION_CONFLICT", exposure_ids=[], reason="conflict", data_gap_paths=[])
        self.assertFalse(self.accepts("ExposureAssessment", assessment))
        assessment["conflict_details"] = dict(
            source="DERIVATIVE_SIDE_CHECK", check_id="V37",
            bundles=[dict(bundle_id="A", schema_version="1.0"), dict(bundle_id="C", schema_version="2.0.1")],
            lineage=dict(generation_id="G", input_hash=H), upstream_direction_code="INPUT_COST",
            assessed_direction="DOWN", evidence_refs=[dict(reference_id="A", version="1"),
                                                       dict(reference_id="C", version="1")],
            affected_legs=[dict(leg_id="LEG", field_path="/price")], review_requirement="recheck")
        self.assertTrue(self.accepts("ExposureAssessment", assessment))
        assessment["exposure_ids"] = ["EXPOSURE"]
        self.assertFalse(self.accepts("ExposureAssessment", assessment))

    def test_checked_decision_requires_checked_inputs(self):
        decision = dict(scenario_id="SCN", snapshot_id="MARKET", inputs_checked_hash=H,
                        decided_at=T, status="COMPUTABLE", inputs_checked=[checked_ref()], gap_refs=[])
        self.assertTrue(self.accepts("ScenarioStatusDecision", decision))
        decision["inputs_checked"][0]["verification_status"] = "PENDING"
        self.assertFalse(self.accepts("ScenarioStatusDecision", decision))

    def test_report_market_anchor_names_the_model_and_path(self):
        ref = dict(anchor_type="MODEL_RUN", model_run_id="MODEL", snapshot_id="MARKET", field_path=MARKET_PATH)
        self.assertTrue(self.accepts("ReportMarketRef", ref))
        self.assertFalse(self.accepts("ReportMarketRef", {**ref, "anchor_type": "MARKET_SNAPSHOT"}))

    def test_hashes_are_formally_independent(self):
        from app.derivative.m1_contract import content_hash

        value = dict(as_of=T, input_hash=H, generated_at=T, content_hash=H, label="期货")
        canonical = ('{"as_of":"2030-01-01T09:00:00+08:00","input_hash":"' + H + '","label":"期货"}')
        self.assertEqual(content_hash(value), hashlib.sha256(canonical.encode("utf-8")).hexdigest())
        self.assertNotEqual(content_hash({**value, "as_of": "2030-01-02T09:00:00+08:00"}), content_hash(value))

    def test_report_coverage_requires_exact_field_and_checked_run(self):
        from app.derivative.m1_contract import validate_model_market_refs

        price = {**UNKNOWN, "value": 1, "value_type": "NUMBER", "unit": "CNY/tonne", "observed_at": T,
                 "source_ref": "REF", "permission_ref": "P", "field_status": "PUBLIC_CORROBORATED",
                 "verification_status": "CHECKED"}
        snap = dict(market_snapshot_id="MARKET", quotes=[dict(fields=dict(price_or_volatility=price))])
        upstream = dict(bundle_id="INPUT", schema_version="2.0.1", market_snapshots=[snap],
                        source_refs=[dict(source_record_id="REF", permission_ref="P")],
                        permission_records=[dict(permission_id="P", report_display="ALLOWED")])
        model = dict(model_run_id="MODEL", input_hash=H, input_refs=[checked_ref()],
                     market_snapshot_id="MARKET", validation_status="CHECKED", applicability_status="CHECKED")
        anchored = dict(anchor_type="MODEL_RUN", model_run_id="MODEL", snapshot_id="MARKET", field_path=MARKET_PATH)
        bundle = dict(input_hash=H, model_runs=[model], report_market_refs=[anchored])
        self.assertTrue(validate_model_market_refs(bundle, upstream).accepted)
        model["input_refs"][0]["field_path"] = "/quotes/0/fields"
        self.assertFalse(validate_model_market_refs(bundle, upstream).accepted)
        model["input_refs"][0]["field_path"] = MARKET_PATH
        model["validation_status"] = "PENDING"
        self.assertFalse(validate_model_market_refs(bundle, upstream).accepted)
        model["validation_status"] = "CHECKED"
        model["input_refs"][0]["source_ref"] = "UNRELATED"
        self.assertIn("REPORT_MARKET_FIELD_PROVENANCE_MISMATCH", validate_model_market_refs(bundle, upstream).codes)
        model["input_refs"][0]["source_ref"] = "REF"
        model["market_snapshot_id"] = "UNRESOLVED"
        self.assertFalse(validate_model_market_refs(bundle, upstream).accepted)

    def test_market_metadata_or_unverified_source_is_not_field_coverage(self):
        from app.derivative.m1_contract import validate_model_market_refs

        snap = dict(market_snapshot_id="MARKET", observed_at=T, quotes=[])
        upstream = dict(bundle_id="INPUT", schema_version="2.0.1", market_snapshots=[snap],
                        source_refs=[], permission_records=[])
        claimed = {**checked_ref(), "field_path": "/quotes"}
        model = dict(model_run_id="MODEL", input_hash=H, input_refs=[claimed],
                     market_snapshot_id="MARKET", validation_status="CHECKED", applicability_status="CHECKED")
        anchored = dict(anchor_type="MODEL_RUN", model_run_id="MODEL", snapshot_id="MARKET", field_path="/quotes")
        bundle = dict(input_hash=H, model_runs=[model], report_market_refs=[anchored])
        self.assertFalse(validate_model_market_refs(bundle, upstream).accepted)

    def test_scenario_cannot_duplicate_or_use_future_available_input(self):
        from app.derivative.m1_contract import canonical_hash, validate_scenario_decisions

        first = dict(scenario_id="SCN", snapshot_id="MARKET", decided_at=T, status="COMPUTABLE",
                     inputs_checked=[checked_ref()], gap_refs=[])
        first["inputs_checked_hash"] = canonical_hash(first["inputs_checked"])
        self.assertTrue(validate_scenario_decisions([first]).accepted)
        self.assertFalse(validate_scenario_decisions([first, {**first, "scenario_id": "OTHER"}]).accepted)
        future = copy.deepcopy(first)
        future["inputs_checked"][0]["available_at"] = "2030-01-02T09:00:00+08:00"
        future["inputs_checked_hash"] = canonical_hash(future["inputs_checked"])
        self.assertFalse(validate_scenario_decisions([future]).accepted)
        other_snapshot = {**first, "snapshot_id": "UNRELATED"}
        self.assertFalse(validate_scenario_decisions([other_snapshot]).accepted)

    def test_summary_declaration_and_unknown_gap_match(self):
        from app.derivative.m1_contract import validate_business_data_statement

        leg_path = "/exposure_inputs/0/business_legs/0/fields/"
        detail = self.schema["$defs"]["BusinessLeg"]["allOf"][0]["then"]["properties"]["fields"]
        paths = [leg_path + key for key in detail["allOf"][1]["required"]]
        group = dict(business_legs=[dict(leg_granularity="SUMMARY", fields=dict(quantity_schedule=UNKNOWN))])
        data = dict(exposure_inputs=[group], business_data_statement=dict(granularity="SUMMARY", unknown_field_paths=paths),
                    data_gaps=[dict(field_path=path) for path in paths])
        self.assertTrue(validate_business_data_statement(data).accepted)
        self.assertFalse(validate_business_data_statement({**data, "data_gaps": []}).accepted)

    def test_complete_patch_bundle_checks_version_and_chain_reference(self):
        from app.derivative.m1_contract import content_hash, validate_m1_bundle

        base = json.loads((ROOT / "仿真数据" / "单企业停估DerivativesBundle.json").read_bytes())
        base.update(schema_version="2.0.1", scenario_status_decision=[], report_market_refs=[],
                    cross_package_outcome_refs=[])
        for exposure in base["exposures"]:
            for leg in exposure["business_legs"]:
                leg["leg_granularity"] = "DETAILED"
        base["content_hash"] = content_hash(base)
        self.assertTrue(validate_m1_bundle(base).accepted)
        self.assertFalse(validate_schema(base, load_bundle_schema()).accepted)
        changes = (
            {"scenario_status_decision": None},
            {"outcome": "CONTRACT_VIOLATION"},
            {"market_snapshots": [{"market_snapshot_id": "BARE"}]},
            {"cross_package_outcome_refs": [dict(review_record_id="D", assessment_id="UNKNOWN", blocking_scope="GROUP")]},
        )
        for change in changes:
            with self.subTest(change=change):
                invalid = {**base, **change}
                invalid["content_hash"] = content_hash(invalid)
                self.assertFalse(validate_m1_bundle(invalid).accepted)
        base["task_id"] = "ANOTHER_TASK"
        self.assertIn("CONTENT_HASH_MISMATCH", validate_m1_bundle(base).codes)

    def test_all_local_schema_refs_resolve(self):
        def visit(value):
            if isinstance(value, dict):
                if "$ref" in value:
                    ref = value["$ref"]
                    self.assertTrue(ref.startswith("#/$defs/"), ref)
                    self.assertIn(ref.rsplit("/", 1)[-1], self.schema["$defs"])
                for child in value.values():
                    visit(child)
            elif isinstance(value, list):
                for child in value:
                    visit(child)

        visit(self.schema)
