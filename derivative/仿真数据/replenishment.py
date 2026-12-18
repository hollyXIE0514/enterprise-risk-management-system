"""Test-only missing quantity, supplement request, and new-generation replay."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from app.derivative.bundle_output import prepare_input_gap_bundle
from app.derivative.data_requirements import DataNeed, check_replacement_generation
from app.derivative.exposure_assessment import assess_affine_exposure
from app.derivative.input_acceptance import InputIdentity
from app.derivative.schema_validation import load_bundle_schema, validate_schema
from enterprise_case import build_enterprise_case
from futures_vertical import run_futures_vertical
from simulate import _digest, _schedule, validation_projection


def identity(bundle: dict) -> InputIdentity:
    return InputIdentity(*(
        bundle[key] for key in ("bundle_id", "task_id", "company_id",
                               "case_bundle_id", "as_of", "generation_id",
                               "input_version", "input_hash")))


def _refresh_hashes(fixture: dict) -> None:
    raw = fixture["input_bundle"]
    raw["input_hash"] = _digest(raw)
    scenario_set = fixture["scenario_set"]
    scenario_set["generation_id"] = raw["generation_id"]
    scenario_set["base_input_hash"] = raw["input_hash"]
    scenario_set["input_hash"] = _digest(scenario_set)


def build_gap_fixture() -> dict:
    fixture = build_enterprise_case()
    claim = fixture["input_bundle"]["exposure_inputs"][0]["business_legs"][0]["fields"]["quantity_schedule"]
    claim["value"] = None
    claim["field_status"] = "UNKNOWN"
    claim["verification_status"] = "PENDING"
    fixture["manifest"]["variant"] = "PURCHASE_QUANTITY_UNKNOWN"
    _refresh_hashes(fixture)
    return fixture


def build_gap_output(fixture: dict) -> dict:
    projected = validation_projection(fixture)
    assessment = assess_affine_exposure(
        projected, reference_id="SYN_FUTURE_PRICE",
        underlying_ref="SYN_FUTURE_001")
    group = projected["exposure_inputs"][0]
    need = DataNeed(
        "exposure_inputs[0].business_legs[0].fields.quantity_schedule",
        "QUANTITY_UNKNOWN", "EXPOSURE", "internal_calculation",
        "2030-07", "tonne", exposure_input_id=group["exposure_input_id"],
        risk_path_id=group["risk_path_id"])
    output = prepare_input_gap_bundle(projected, assessment, needs=(need,))
    output["classification"] = "SYNTHETIC_TEST_ONLY"
    if not validate_schema(output, load_bundle_schema()).accepted:
        raise ValueError("gap output fails v2 schema")
    return output


def build_replacement_fixture(gap_fixture: dict) -> dict:
    replacement = copy.deepcopy(gap_fixture)
    raw = replacement["input_bundle"]
    claim = raw["exposure_inputs"][0]["business_legs"][0]["fields"]["quantity_schedule"]
    if claim["field_status"] != "UNKNOWN":
        raise ValueError("replacement requires prior unknown quantity")
    claim["value"] = _schedule(90)
    claim["field_status"] = "SYNTHETIC_TEST_ONLY"
    claim["verification_status"] = "CHECKED"
    raw["generation_id"] = "SYN_COMPLETE_GENERATION_002"
    raw["input_version"] = 2
    replacement["risk_case_bundle"]["generation_id"] = raw["generation_id"]
    replacement["manifest"].update({
        "variant": "PURCHASE_QUANTITY_REPLENISHED",
        "generator_version": "6", "replaces_generation_id": gap_fixture["input_bundle"]["generation_id"],
    })
    _refresh_hashes(replacement)
    if not check_replacement_generation(
            identity(gap_fixture["input_bundle"]), identity(raw)).accepted:
        raise ValueError("replacement generation gate failed")
    return replacement


if __name__ == "__main__":
    gap_fixture = build_gap_fixture()
    gap_output = build_gap_output(gap_fixture)
    replacement = build_replacement_fixture(gap_fixture)
    replacement_result = run_futures_vertical(replacement)
    if replacement_result["status"] != "TEST_ONLY_CALCULATED":
        raise ValueError("replacement did not calculate: " + str(replacement_result))
    for name, value in (
        ("单企业缺数输入.json", gap_fixture),
        ("单企业缺数补交DerivativesBundle.json", gap_output),
        ("单企业补交新代次输入.json", replacement),
        ("单企业补交期货运行结果.json", replacement_result),
    ):
        (HERE / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
