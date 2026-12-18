"""Synthetic stage pipeline: frozen contract examples adapted to a real run.

SYNTHETIC ONLY. These stages feed the fixed v1 contract examples from
``docs/d0/examples`` into the worker so the base platform (persistence,
generation guard, contract checks, explainable failures) can be exercised end
to end before the real A/C/B modules land. They produce no enterprise fact:
company ids, generations and input hashes come from the run itself, and every
bundle keeps its ``SYNTHETIC`` markers. Nothing here is wired into the CLI or
demo/live paths; it exists for integration tests and future adapter reference.
"""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

from .stage_pipeline import StageSuspended, StageSpec

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "docs/d0/examples"

_CASE = "qualitative-case-bundle.json"
_DERIVATIVES = "derivatives-bundle.synthetic.json"
_REPORT = "report-result.synthetic.json"
_DERIVATIVES_QUALITATIVE = "derivatives-bundle.qualitative.synthetic.json"
_REPORT_QUALITATIVE = "report-result.qualitative.synthetic.json"


def load_example(name: str) -> dict:
    return json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))


def adapt_envelope(bundle: dict, run, *, bundle_prefix: str, as_of: str | None = None) -> dict:
    """Retarget a frozen example envelope onto the current run's identity fields.

    Internal references are retargeted too: risk-path steps, fact cards and
    case records must name the current legal entity, or the frozen
    ``company:*`` contract rules reject the bundle.
    """
    adapted = copy.deepcopy(bundle)
    adapted["task_id"] = run.task_id
    adapted["company_id"] = run.company_id
    adapted["generation_id"] = run.generation_id
    adapted["input_version"] = run.input_version
    adapted["input_hash"] = run.input_hash
    adapted["as_of"] = as_of or date.today().isoformat()
    adapted["bundle_id"] = f"{bundle_prefix}-{run.generation_id}"
    for path in adapted.get("risk_paths", []) or []:
        for step_name in ("business_link", "exposure_direction", "transmission", "business_impact"):
            if step_name in path:
                path[step_name]["company_id"] = run.company_id
    for card in adapted.get("fact_cards", []) or []:
        card["company_id"] = run.company_id
    for record in adapted.get("case_records", []) or []:
        record["company_id"] = run.company_id
    for model_run in adapted.get("model_runs", []) or []:
        model_run["input_hash"] = run.input_hash
    return adapted


def case_stage(as_of: str | None = None):
    def fn(run, bundles: dict) -> tuple[dict, str]:
        doc = adapt_envelope(load_example(_CASE), run, bundle_prefix="CASE-BUNDLE", as_of=as_of)
        return doc, "ANALYZING"

    return fn


def derivatives_stage(as_of: str | None = None, example: str = _DERIVATIVES):
    def fn(run, bundles: dict) -> tuple[dict, str]:
        doc = adapt_envelope(load_example(example), run, bundle_prefix="DERIV-BUNDLE", as_of=as_of)
        case = bundles.get("CaseAnalysisBundle")
        if case is not None:
            doc["case_bundle_id"] = case["bundle_id"]
        if doc.get("exposures"):
            doc["exposures"][0]["commodity_role"]["value"] = (
                case["risk_paths"][0]["commodity"] if case else doc["exposures"][0]["commodity_role"]["value"]
            )
        return doc, "COMPUTING"

    return fn


def report_stage(as_of: str | None = None, example: str = _REPORT):
    def fn(run, bundles: dict) -> tuple[dict, str]:
        doc = adapt_envelope(load_example(example), run, bundle_prefix="REPORT", as_of=as_of)
        case = bundles.get("CaseAnalysisBundle")
        derivatives = bundles.get("DerivativesBundle")
        if case is not None:
            doc["case_bundle_id"] = case["bundle_id"]
        if derivatives is not None:
            doc["derivatives_bundle_id"] = derivatives["bundle_id"]
        return doc, "REPORT_VERIFYING"

    return fn


def synthetic_pipeline(as_of: str | None = None) -> list[StageSpec]:
    """Quantitative chain: quantified futures plus a suspended options branch (P1)."""
    return [
        StageSpec("riskcase", "case_analysis_bundles", "ANALYZING", case_stage(as_of)),
        StageSpec("derivative", "derivatives_bundles", "COMPUTING", derivatives_stage(as_of)),
        StageSpec("derivreport", "deriv_report_results", "REPORT_VERIFYING", report_stage(as_of)),
    ]


def qualitative_pipeline(as_of: str | None = None) -> list[StageSpec]:
    """Qualitative chain: exposure unknowns leave the only branch QUALITATIVE_ONLY (R2/Q1)."""
    return [
        StageSpec("riskcase", "case_analysis_bundles", "ANALYZING", case_stage(as_of)),
        StageSpec("derivative", "derivatives_bundles", "COMPUTING",
                  derivatives_stage(as_of, example=_DERIVATIVES_QUALITATIVE)),
        StageSpec("derivreport", "deriv_report_results", "REPORT_VERIFYING",
                  report_stage(as_of, example=_REPORT_QUALITATIVE)),
    ]


def suspended_case_stage(gap_code: str, as_of: str | None = None):
    """RiskCase stage that stops with an explicit non-success bundle."""

    def fn(run, bundles: dict) -> tuple[dict, str]:
        doc = adapt_envelope(load_example("case-bundle.nonsuccess.json"), run,
                             bundle_prefix="CASE-BUNDLE", as_of=as_of)
        doc["outcome"] = "SOURCE_PERMISSION_UNKNOWN" if gap_code == "SOURCE_PERMISSION_UNKNOWN" else doc["outcome"]
        doc["gap_code"] = gap_code
        raise StageSuspended(gap_code, bundle_doc=doc, detail="synthetic non-success case bundle")

    return fn
