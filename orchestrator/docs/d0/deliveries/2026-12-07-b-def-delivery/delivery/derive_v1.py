"""Frozen-schema Derivative batch adapter for the supplied synthetic A case."""

import argparse
from datetime import date
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
TASK_B = HERE.parent
CHECKS = TASK_B / "contract-check"
PROJECT = next((p for p in HERE.parents if (p / "backend/app/derivative/pricing_futures.py").is_file()), None)
PROFILES = ("all-products", "valuation-suspended")
CASE_FIELDS = ("schema_version", "task_id", "company_id", "generation_id", "input_version", "input_hash", "as_of")
TERMS_FIELDS = ("contract_id", "notional", "currency", "start", "end", "counterparty", "credit_rating")
DEMO_REF = "DEF-B3-SYNTHETIC-FIXTURE-001"
FUTURE = "COMMODITY_LINEAR__FUTURE"
sys.path.insert(0, str(CHECKS))

from bundle_contract import check_chain


def project_root(path: Path | None = None) -> Path:
    selected = path.resolve() if path is not None else PROJECT
    required = ("backend/app/derivative/pricing_futures.py", "仿真数据/单企业业务基线.json",
                "仿真数据/全产品核验.json", "仿真数据/run_hedge_accounting_bundle.py")
    if selected is None or not all((selected / name).is_file() for name in required):
        raise ValueError("DERIVATIVE_PROJECT_ROOT_REQUIRED")
    return selected


def read_object(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("JSON_OBJECT_REQUIRED")
    return value


def canonical_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(value: object) -> str:
    return sha256(canonical_bytes(value)).hexdigest()


def field(value, unit, source, *, demo=False):
    return {
        "value": value, "unit": unit,
        "field_status": "USER_PROVIDED_UNCORROBORATED" if demo else "PUBLIC_CORROBORATED",
        "provenance": {
            "source_type": "DEMO_ASSUMPTION" if demo else "PUBLIC_SOURCE",
            "verification_method": "合成联调输入勾稽" if demo else "已验收 A 包风险路径引用核对",
            "verification_status": "CHECKED", "reference_id": source, "version": "1.0",
        },
    }


def _input_quantities(project: Path, fixture: dict) -> tuple:
    source = fixture["quantity_source"]
    base = read_object(project / source["path"])
    if (base["manifest"]["classification"] != "SYNTHETIC_TEST_ONLY" or
            digest(base) != source["canonical_sha256"]):
        raise ValueError("SYNTHETIC_QUANTITY_FIXTURE_REQUIRED")
    group, = base["input_bundle"]["exposure_inputs"]
    leg, = [leg for leg in group["business_legs"] if leg["side"] == "PURCHASE"]
    protection, = group["existing_protections"]
    if protection["covered_leg_ids"] != [leg["leg_id"]]:
        raise ValueError("FIXTURE_COVERAGE_MISMATCH")
    fields = leg["fields"]
    total = fields["quantity_schedule"]["value"]["rows"][0]["quantity"]
    locked = fields["fixed_price_portion"]["value"]
    existing = protection["remaining_quantity"]["value"]
    extracted = {"total": total, "locked": locked, "open": total - locked, "existing_protection": existing}
    if extracted != fixture["quantities"]:
        raise ValueError("FROZEN_QUANTITY_FIXTURE_MISMATCH")
    return base, total, locked, extracted["open"], existing


def _load_existing_batch(project: Path) -> None:
    for directory in ("backend", "仿真数据"):
        path = str(project / directory)
        if path not in sys.path:
            sys.path.insert(0, path)


def _verify_existing_batch(project, fixture, base, profile):
    _load_existing_batch(project)
    if profile == "all-products":
        from futures_vertical import run_futures_vertical

        result = run_futures_vertical(base)
        if result["status"] != "TEST_ONLY_CALCULATED" or result["residual_tonnes"] != fixture["contract"]["notional"]:
            raise ValueError("LEGACY_SYNTHETIC_BATCH_REJECTED")
    else:
        from suspended_bundle import build_test_output

        result = build_test_output()
        if result["model_runs"] or not result["proposals"] or any(
                proposal["branch_status"] != "VALUATION_SUSPENDED" for proposal in result["proposals"]):
            raise ValueError("LEGACY_SUSPENDED_BATCH_REJECTED")


def _calculate_future(case, fixture, terms, project, model_id):
    from app.derivative.calculation_checks import check_independent_value
    from app.derivative.pricing_futures import FuturesMark, price_futures_marks

    marks = fixture["marks"]
    span = (date.fromisoformat(marks["end"]) - date.fromisoformat(marks["start"])).days
    if marks["classification"] != "SYNTHETIC_TEST_ONLY" or span <= 0 or marks["end"] > case["as_of"]:
        raise ValueError("MARKET_TIMING_OR_CLASSIFICATION_INVALID")
    start, end = marks["prices"]
    variation = price_futures_marks(
        [FuturesMark(0, start, 1), FuturesMark(span / 365, end, marks["discount_factor"])],
        "LONG", terms["notional"], 1,
    ).variation_present_value
    check = check_independent_value(variation, marks["expected_variation_cny"],
                                    absolute_tolerance=0.005, relative_tolerance=0)
    if not check.passed:
        raise ValueError("SYNTHETIC_FUTURE_INDEPENDENT_CHECK_FAILED")
    return {
        "model_run_id": model_id, "input_hash": case["input_hash"],
        "market_snapshot_id": "DEF-B3-SYNTHETIC-MARKS-001", "market_as_of": marks["end"],
        "field_version_refs": [f"{DEMO_REF}@{fixture['version']}"],
        "model_version": "futures-marks", "code_version": sha256(
            (project / "backend/app/derivative/pricing_futures.py").read_bytes()).hexdigest(),
        "dependency_version": "Python-standard-library",
        "classification": "SYNTHETIC_TEST_ONLY",
        "parameters": {"marks": marks["prices"], "price_unit": marks["price_unit"],
                       "synthetic_mark_dates": [marks["start"], marks["end"]],
                       "discount_factor": marks["discount_factor"], "quantity_tonnes": terms["notional"]},
        "validation_status": "CHECKED",
        "results": {"variation_present_value": {"value": variation, "unit": "CNY"}},
        "limitations": ["合成两时点盯市校验", "无企业实际敞口、可执行报价或会计估值"],
    }


def build_bundle(case: dict, profile: str, project: Path | None = None) -> dict:
    if profile not in PROFILES:
        raise ValueError("UNSUPPORTED_PROFILE")
    fixture = read_object(HERE / "fixtures.json")
    if (case.get("kind") != "CaseAnalysisBundle" or case.get("schema_version") != "1.0" or
            case.get("outcome") != "SUCCESS" or case.get("identity_status") != "CONFIRMED" or
            digest(case) != fixture["case_canonical_sha256"]):
        raise ValueError("CASE_REFERENCE_MISMATCH")
    project = project_root(project)
    path, = [item for item in case["risk_paths"] if item["risk_path_id"] == fixture["risk_path_id"]]
    commodity_ref = path["business_link"]["reference_ids"][0]
    direction_ref = path["exposure_direction"]["reference_ids"][0]
    if fixture["classification"] != "SYNTHETIC_TEST_ONLY":
        raise ValueError("SYNTHETIC_DELIVERY_FIXTURE_REQUIRED")
    base, total, locked, opened, existing = _input_quantities(project, fixture)
    _verify_existing_batch(project, fixture, base, profile)
    terms = fixture["contract"]
    span = (date.fromisoformat(terms["end"]) - date.fromisoformat(terms["start"])).days
    exposure = {
        "exposure_id": "DEF-B3-SYNTHETIC-EXPOSURE-001", "risk_path_id": path["risk_path_id"],
        "commodity_role": field(path["commodity"], None, commodity_ref),
        "direction": field(path["direction_code"], None, direction_ref),
        "quantity": field(total, "tonne", DEMO_REF, demo=True),
        "locked_quantity": field(locked, "tonne", DEMO_REF, demo=True),
        "open_quantity": field(opened, "tonne", DEMO_REF, demo=True),
        "hedge_existing": field(existing, "tonne", DEMO_REF, demo=True),
        "unreconciled_quantity": field(total - locked - opened, "tonne", DEMO_REF, demo=True),
        "tenor": field(span, "day", DEMO_REF, demo=True),
        "price_basis": field("合成结算价差", "CNY/tonne", DEMO_REF, demo=True),
        "exposure_source_status": "MIXED",
    }
    if profile == "all-products":
        audit = read_object(project / "仿真数据/全产品核验.json")
        structures = sorted(key for key, entry in audit["cases"].items()
                            if entry["status"] == "STRUCTURAL_FIXTURE_READY")
        if digest(audit) != fixture["product_audit_sha256"] or len(structures) != audit["structure_cases"] or FUTURE not in structures:
            raise ValueError("FULL_PRODUCT_STRUCTURAL_AUDIT_INCOMPLETE")
    else:
        structures = [FUTURE]
    proposals, models = [], []
    for code in structures:
        contract_id = f"DEF-B3-SYN-{code}"
        run_id = "DEF-B3-SYNTHETIC-FUTURE-MARKS-001" if profile == "all-products" and code == FUTURE else None
        if run_id:
            models.append(_calculate_future(case, fixture, terms, project, run_id))
        proposals.append({
            "proposal_id": f"DEF-B3-PROP-{code}", "exposure_id": exposure["exposure_id"],
            "product_type": code, "product_code": code.split("__", 1)[0],
            "contract_id": contract_id, "contract_terms": {"contract_id": contract_id, **terms},
            "terms_version": fixture["version"], "model_run_id": run_id,
            "branch_status": "QUANTIFIED" if run_id else "VALUATION_SUSPENDED",
            "branch_reason": "合成两点期货盯市已独立验算" if run_id else "缺少该分支的获准行情及适用性证据，保留结构并停估",
        })
    bundle = {
        **{key: case[key] for key in CASE_FIELDS}, "kind": "DerivativesBundle", "producer_node": "derivative",
        "case_bundle_id": case["bundle_id"], "reference_ids": sorted({commodity_ref, direction_ref, DEMO_REF}),
        "classification": fixture["classification"], "fixture_profile": profile,
        "fixture_hash": digest(fixture),
        "demo_markers": [DEMO_REF, exposure["exposure_id"], *[model["model_run_id"] for model in models]],
        "exposures": [exposure], "proposals": proposals, "model_runs": models,
        "data_gaps": ["真实企业的未锁价量、既有保护明细和可执行条款缺失。数量及合约条款只用于结构联调。"],
    }
    bundle["bundle_id"] = "DEF-B3-" + digest(bundle)[:32]
    bundle["content_hash"] = digest(bundle)
    validate_delivery(case, bundle)
    return bundle


def validate_delivery(case, bundle):
    stable = {key: value for key, value in bundle.items() if key not in ("content_hash", "generated_at")}
    if bundle.get("content_hash") != digest(stable):
        raise ValueError("CONTENT_HASH_MISMATCH")
    for key in CASE_FIELDS:
        if bundle.get(key) != case[key]:
            raise ValueError(f"ENVELOPE_MISMATCH:{key}")
    violations = check_chain(case, bundle)
    if violations:
        raise ValueError("; ".join(v.rule for v in violations))
    for exposure in bundle["exposures"]:
        total, locked, opened, unknown, existing = (
            exposure[key]["value"] for key in
            ("quantity", "locked_quantity", "open_quantity", "unreconciled_quantity", "hedge_existing"))
        if (any(type(x) not in (int, float) or not isfinite(x) or x < 0 for x in (total, locked, opened, unknown, existing)) or
                abs(total - locked - opened) > 1e-4 or unknown != 0 or opened - existing <= 0):
            raise ValueError("QUANTITY_RECONCILIATION_FAILED")
    for proposal in bundle["proposals"]:
        terms = proposal["contract_terms"]
        if (any(not isinstance(terms.get(key), str) or not terms[key].strip()
                for key in TERMS_FIELDS if key != "notional") or
                terms["contract_id"] != proposal["contract_id"] or
                type(terms.get("notional")) not in (int, float) or not isfinite(terms["notional"]) or
                terms["notional"] <= 0 or terms["notional_unit"] != "tonne" or
                date.fromisoformat(terms["end"]) <= date.fromisoformat(terms["start"])):
            raise ValueError("CONTRACT_TERMS_INVALID")


def profile_for_case(case_path: Path) -> str:
    selector = case_path.parent / "derive-profile.json"
    if selector.is_file():
        return read_object(selector)["profile"]
    if case_path.resolve() == (TASK_B / "A-bundle-reference.json").resolve():
        return "all-products"
    raise ValueError("CASE_PROFILE_REQUIRED")


def deliver(case_path: Path, output_dir: Path, profile: str | None = None,
            project: Path | None = None, *, case: dict | None = None) -> Path:
    output_dir = output_dir.resolve()
    if not output_dir.is_relative_to(HERE):
        raise ValueError("OUTPUT_OUTSIDE_DELIVERY_DIRECTORY")
    profile = profile or profile_for_case(case_path)
    project = project_root(project)
    if case is None:
        case = read_object(case_path)
    bundle = build_bundle(case, profile, project)
    from run_hedge_accounting_bundle import _publish

    path = output_dir / f"DerivativesBundle_{case['task_id']}_{case['generation_id']}_{profile}.json"
    _publish(path, canonical_bytes(bundle) + b"\n")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, default=TASK_B / "A-bundle-reference.json")
    parser.add_argument("--verify-only", type=Path, help="Validate an existing v1 bundle without writing.")
    parser.add_argument("--output-dir", type=Path, default=HERE / "generated")
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument("--project-root", type=Path)
    args = parser.parse_args()
    try:
        if args.verify_only:
            validate_delivery(read_object(args.case), read_object(args.verify_only))
            print("DERIVATIVE DELIVERY CHECKS PASS")
            return 0
        path = deliver(args.case, args.output_dir, args.profile, args.project_root)
    except (OSError, ValueError, KeyError, TypeError, ImportError, IndexError, RecursionError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 1
    print(json.dumps({"derivatives_bundle_path": str(path)}, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
