"""Cross-package semantic checks for the frozen v1 Agent bundle contract.

Schema validation only proves structure. These rules enforce what the schema
cannot express: bundles of the same chain must share one task, one company, one
generation and one input hash; downstream links must point at the upstream
bundle ids; commodities, directions and market timing must match across
packages. The worker (D2) calls these checks before persisting any package.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

ENVELOPE_IDENTITY_FIELDS = (
    "schema_version",
    "task_id",
    "company_id",
    "generation_id",
    "input_version",
    "input_hash",
)

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class ContractViolation:
    """One failed rule, carrying a stable rule id for tests and audit."""

    rule: str
    detail: str

    def __str__(self) -> str:  # pragma: no cover - convenience only
        return f"{self.rule}: {self.detail}"


def _rule(rule: str, detail: str) -> ContractViolation:
    return ContractViolation(rule=rule, detail=detail)


def check_case_bundle(bundle: dict) -> list[ContractViolation]:
    """Internal consistency of one CaseAnalysisBundle (beyond schema)."""
    violations: list[ContractViolation] = []
    company_id = bundle.get("company_id")
    for path in bundle.get("risk_paths", []) or []:
        for step_name in ("business_link", "exposure_direction", "transmission", "business_impact"):
            step = path.get(step_name) or {}
            if step.get("company_id") not in (None, company_id):
                violations.append(_rule(
                    "company:step",
                    f"risk path {path.get('risk_path_id')} step {step_name} "
                    f"belongs to {step.get('company_id')}, not {company_id}",
                ))
    for card in bundle.get("fact_cards", []) or []:
        if card.get("company_id") not in (None, company_id):
            violations.append(_rule(
                "company:fact_card",
                f"fact card {card.get('fact_card_id')} belongs to "
                f"{card.get('company_id')}, not {company_id}",
            ))
    for record in bundle.get("case_records", []) or []:
        if record.get("company_id") not in (None, company_id):
            violations.append(_rule(
                "company:case_record",
                f"case record {record.get('case_record_id')} belongs to "
                f"{record.get('company_id')}, not {company_id}",
            ))
    return violations


def _check_envelopes_match(bundles: list[dict]) -> list[ContractViolation]:
    violations: list[ContractViolation] = []
    first = bundles[0]
    for other in bundles[1:]:
        for field in ENVELOPE_IDENTITY_FIELDS:
            if other.get(field) != first.get(field):
                violations.append(_rule(
                    f"envelope:{field}",
                    f"{other.get('kind')} has {field}={other.get(field)!r}, "
                    f"chain anchor ({first.get('kind')}) has {first.get(field)!r}",
                ))
    return violations


def check_chain(case: dict, derivatives: dict | None = None, report: dict | None = None) -> list[ContractViolation]:
    """Check case -> derivatives -> report as one frozen-input chain.

    All checks are pure: no MongoDB, no Redis, no network. Empty result means
    the chain is semantically consistent; otherwise each violation names one
    failed rule.
    """
    violations: list[ContractViolation] = list(check_case_bundle(case))
    bundles: list[dict] = [case]
    case_bundle_id = case.get("bundle_id")
    as_of = case.get("as_of", "")

    if derivatives is not None:
        bundles.append(derivatives)
        if derivatives.get("case_bundle_id") != case_bundle_id:
            violations.append(_rule(
                "link:case_bundle_id",
                f"DerivativesBundle.case_bundle_id={derivatives.get('case_bundle_id')!r} "
                f"!= CaseAnalysisBundle.bundle_id={case_bundle_id!r}",
            ))
        if (case.get("outcome") or "SUCCESS") != "SUCCESS":
            violations.append(_rule(
                "link:case_outcome",
                "DerivativesBundle must not consume a non-success CaseAnalysisBundle "
                f"(outcome={case.get('outcome')!r})",
            ))

        exposures = {e.get("exposure_id"): e for e in derivatives.get("exposures", []) or []}
        model_runs = {m.get("model_run_id"): m for m in derivatives.get("model_runs", []) or []}
        risk_paths = case.get("risk_paths", []) or []
        commodities = {p.get("commodity") for p in risk_paths}
        directions_by_commodity: dict[str, set[str]] = {}
        for path in risk_paths:
            directions_by_commodity.setdefault(path.get("commodity"), set()).add(path.get("direction_code"))

        for proposal in derivatives.get("proposals", []) or []:
            exposure = exposures.get(proposal.get("exposure_id"))
            if exposure is None:
                violations.append(_rule(
                    "ref:exposure",
                    f"proposal {proposal.get('proposal_id')} references unknown "
                    f"exposure {proposal.get('exposure_id')!r}",
                ))
                continue
            role = (exposure.get("commodity_role") or {}).get("value")
            if role is not None and role not in commodities:
                violations.append(_rule(
                    "commodity:unknown",
                    f"exposure {exposure.get('exposure_id')} commodity {role!r} is not "
                    f"covered by any case bundle risk path",
                ))
                continue
            direction = (exposure.get("direction") or {}).get("value")
            if direction is not None and direction not in directions_by_commodity.get(role, set()):
                violations.append(_rule(
                    "direction:mismatch",
                    f"exposure {exposure.get('exposure_id')} direction {direction!r} does not "
                    f"match any case bundle risk path for commodity {role!r}",
                ))
            model_run_id = proposal.get("model_run_id")
            if proposal.get("branch_status") == "QUANTIFIED":
                model_run = model_runs.get(model_run_id)
                if model_run is None:
                    violations.append(_rule(
                        "ref:model_run",
                        f"QUANTIFIED proposal {proposal.get('proposal_id')} references "
                        f"unknown model run {model_run_id!r}",
                    ))
                elif model_run.get("validation_status") != "CHECKED":
                    violations.append(_rule(
                        "branch:quantified-validation",
                        f"QUANTIFIED proposal {proposal.get('proposal_id')} uses model run "
                        f"{model_run_id} with validation_status="
                        f"{model_run.get('validation_status')!r}, not CHECKED",
                    ))

        for model_run in derivatives.get("model_runs", []) or []:
            if model_run.get("input_hash") != case.get("input_hash"):
                violations.append(_rule(
                    "model:input_hash",
                    f"model run {model_run.get('model_run_id')} input_hash does not match "
                    f"the chain input hash",
                ))
            market_as_of = model_run.get("market_as_of")
            if market_as_of is not None and _DATE.match(market_as_of) and _DATE.match(as_of):
                if date.fromisoformat(market_as_of) > date.fromisoformat(as_of):
                    violations.append(_rule(
                        "model:market_as_of",
                        f"model run {model_run.get('model_run_id')} market_as_of={market_as_of} "
                        f"is later than the bundle as_of={as_of} (wrong market timing)",
                    ))

    if report is not None:
        bundles.append(report)
        if report.get("case_bundle_id") != case_bundle_id:
            violations.append(_rule(
                "link:report_case_bundle_id",
                f"DerivReportResult.case_bundle_id={report.get('case_bundle_id')!r} "
                f"!= CaseAnalysisBundle.bundle_id={case_bundle_id!r}",
            ))
        if derivatives is not None:
            if report.get("derivatives_bundle_id") != derivatives.get("bundle_id"):
                violations.append(_rule(
                    "link:derivatives_bundle_id",
                    f"DerivReportResult.derivatives_bundle_id="
                    f"{report.get('derivatives_bundle_id')!r} != DerivativesBundle.bundle_id="
                    f"{derivatives.get('bundle_id')!r}",
                ))
            proposal_ids = {p.get("proposal_id") for p in derivatives.get("proposals", []) or []}
            proposal_exposure = {
                p.get("proposal_id"): p.get("exposure_id") for p in derivatives.get("proposals", []) or []
            }
            model_run_ids = {
                m.get("model_run_id") for m in derivatives.get("model_runs", []) or []
            }
        else:
            proposal_ids, proposal_exposure, model_run_ids = set(), {}, set()

        chapter_numbers = sorted(c.get("chapter_number") for c in report.get("chapters", []) or [])
        if chapter_numbers != list(range(1, 13)):
            violations.append(_rule(
                "report:chapters",
                f"chapters must be exactly 1..12 once each, got {chapter_numbers}",
            ))

        quantified_proposals = set()
        for status in report.get("branch_statuses", []) or []:
            if status.get("proposal_id") not in proposal_ids:
                violations.append(_rule(
                    "ref:branch_proposal",
                    f"branch status references unknown proposal "
                    f"{status.get('proposal_id')!r}",
                ))
            elif status.get("exposure_id") != proposal_exposure.get(status.get("proposal_id")):
                violations.append(_rule(
                    "ref:branch_exposure",
                    f"branch status for proposal {status.get('proposal_id')} carries "
                    f"exposure {status.get('exposure_id')!r}, bundle says "
                    f"{proposal_exposure.get(status.get('proposal_id'))!r}",
                ))
            if status.get("branch_status") == "QUANTIFIED":
                quantified_proposals.add(status.get("proposal_id"))

        if report.get("report_type") == "QUANTITATIVE_RESEARCH" and not quantified_proposals:
            violations.append(_rule(
                "report:quantitative-no-quantified",
                "QUANTITATIVE_RESEARCH requires at least one QUANTIFIED branch",
            ))

        if report.get("report_status") == "REPORT_READY" and "BLOCKING" in (
            report.get("validation_results") or []
        ):
            violations.append(_rule(
                "report:blocked-ready",
                "REPORT_READY must not coexist with a BLOCKING validation result",
            ))

        for mapping in report.get("claim_mappings", []) or []:
            if mapping.get("chapter_number") not in set(chapter_numbers):
                violations.append(_rule(
                    "report:claim-chapter",
                    f"claim {mapping.get('claim_id')} maps to chapter "
                    f"{mapping.get('chapter_number')}, which does not exist",
                ))
            if mapping.get("anchor_type") == "MODEL_RUN" and derivatives is not None:
                if mapping.get("model_run_id") not in model_run_ids:
                    violations.append(_rule(
                        "report:claim-model-run",
                        f"claim {mapping.get('claim_id')} anchors to unknown model run "
                        f"{mapping.get('model_run_id')!r}",
                    ))

    violations.extend(_check_envelopes_match(bundles))
    return violations
