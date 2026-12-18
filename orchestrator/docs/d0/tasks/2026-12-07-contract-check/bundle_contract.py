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

# 判定类字段（R-A3 底线①）：必须由确定性代码产出。provenance.verification_method
# 需含确定性标识（"deterministic" / "确定性"）；LLM/模型生成的判定即拒收。
JUDGMENT_FIELDS = ("score", "band", "red_line_status", "adoption_class")
_DETERMINISTIC_MARK = re.compile(r"deterministic|确定性", re.IGNORECASE)


def _is_demo_marked(provenance) -> bool:
    return isinstance(provenance, dict) and provenance.get("source_type") == "DEMO_ASSUMPTION"


@dataclass(frozen=True)
class ContractViolation:
    """One failed rule, carrying a stable rule id for tests and audit."""

    rule: str
    detail: str

    def __str__(self) -> str:  # pragma: no cover - convenience only
        return f"{self.rule}: {self.detail}"


def _rule(rule: str, detail: str) -> ContractViolation:
    return ContractViolation(rule=rule, detail=detail)


def _field_path_exists(results, field_path) -> bool:
    """A MODEL_RUN claim's field_path must resolve inside the run's results."""
    if not isinstance(field_path, str) or not field_path:
        return False
    node = results
    for part in field_path.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return node is not None


def _anchor_universes(case: dict) -> tuple[set, set, set]:
    """Id universes each report claim anchor family may reference."""
    evidence_ids: set = set(case.get("reference_ids") or [])
    for card in case.get("fact_cards", []) or []:
        evidence_ids.update(card.get("evidence_ids") or [])
    for path in case.get("risk_paths", []) or []:
        for step_name in ("business_link", "exposure_direction", "transmission", "business_impact"):
            evidence_ids.update((path.get(step_name) or {}).get("reference_ids") or [])
    risk_path_ids = {path.get("risk_path_id") for path in case.get("risk_paths", []) or []}
    case_record_ids = {record.get("case_record_id") for record in case.get("case_records", []) or []}
    return evidence_ids, risk_path_ids, case_record_ids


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
        # R-A3 底线①：判定类字段必须确定性代码产出。
        for field_name, field in (record.get("indicators") or {}).items():
            if not isinstance(field, dict) or field_name.lower() not in JUDGMENT_FIELDS:
                continue
            provenance = field.get("provenance") or {}
            method = str((provenance or {}).get("verification_method") or "")
            if not _DETERMINISTIC_MARK.search(method):
                violations.append(_rule(
                    "deterministic_fields",
                    f"case record {record.get('case_record_id')} judgment field "
                    f"{field_name!r} provenance.verification_method={method!r} does not "
                    f"declare deterministic production (must contain 'deterministic'/'确定性')",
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
    evidence_ids, risk_path_ids, case_record_ids = _anchor_universes(case)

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
            # 逐腿方向校验（2026-12-06 裁定，采纳 Derivative 对按商品粒度掩盖冲突的批评）：
            # 敞口声明 risk_path_id 时按该腿的风险路径精确比对；未声明时退化为按商品维度。
            leg_path_id = exposure.get("risk_path_id")
            if leg_path_id is not None:
                leg_path = next((p for p in risk_paths if p.get("risk_path_id") == leg_path_id), None)
                if leg_path is None:
                    violations.append(_rule(
                        "direction:mismatch",
                        f"exposure {exposure.get('exposure_id')} references unknown risk path "
                        f"{leg_path_id!r} (leg-level direction check)",
                    ))
                elif direction is not None and direction != leg_path.get("direction_code"):
                    violations.append(_rule(
                        "direction:mismatch",
                        f"exposure {exposure.get('exposure_id')} (leg {leg_path_id}) direction "
                        f"{direction!r} does not match its risk path direction "
                        f"{leg_path.get('direction_code')!r}",
                    ))
            elif direction is not None and direction not in directions_by_commodity.get(role, set()):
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

        # claim_id 查重（A 复验 P1-4）：对象数组的 uniqueItems 不查字段，需代码查重。
        claim_ids = [m.get("claim_id") for m in report.get("claim_mappings", []) or []]
        duplicated = {cid for cid in claim_ids if cid is not None and claim_ids.count(cid) > 1}
        if duplicated:
            violations.append(_rule(
                "report:claim-id-unique",
                f"claim ids must be unique; duplicated: {sorted(duplicated)}",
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

        if report.get("report_type") in ("QUANTITATIVE_RESEARCH", "STRESS_TEST") and not quantified_proposals:
            violations.append(_rule(
                "report:quantitative-no-quantified",
                f"{report.get('report_type')} requires at least one QUANTIFIED branch "
                f"(STRESS_TEST carries the equivalent constraint per the 2026-12-05 ruling)",
            ))

        # R-A3 底线②：DEMO_ASSUMPTION 标注向下游透传。上游包中任一对象带演示
        # provenance 时，报告主张若锚定该对象，必须在 demo_markers 登记同一 ID。
        demo_ids: set = set()
        for record in case.get("case_records", []) or []:
            if _is_demo_marked(record.get("provenance")):
                demo_ids.add(record.get("case_record_id"))
            for field in (record.get("indicators") or {}).values():
                if isinstance(field, dict) and _is_demo_marked(field.get("provenance")):
                    demo_ids.add(record.get("case_record_id"))
        for card in case.get("fact_cards", []) or []:
            if _is_demo_marked(card.get("provenance")):
                demo_ids.add(card.get("fact_card_id"))
                for evidence_id in card.get("evidence_ids") or []:
                    demo_ids.add(evidence_id)
        if demo_ids and report is not None:
            markers = set(report.get("demo_markers") or [])
            for mapping in report.get("claim_mappings", []) or []:
                anchor_id = mapping.get("anchor_id")
                if mapping.get("anchor_type") in ("CASE_RECORD", "EVIDENCE") and anchor_id in demo_ids \
                        and anchor_id not in markers:
                    violations.append(_rule(
                        "demo_label_propagation",
                        f"claim {mapping.get('claim_id')} anchors demo-marked source "
                        f"{anchor_id!r} (provenance.source_type=DEMO_ASSUMPTION) but the id is "
                        f"missing from report.demo_markers",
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
            anchor_type = mapping.get("anchor_type")
            anchor_id = mapping.get("anchor_id")
            if anchor_type == "MODEL_RUN" and derivatives is not None:
                if mapping.get("model_run_id") not in model_run_ids:
                    violations.append(_rule(
                        "report:claim-model-run",
                        f"claim {mapping.get('claim_id')} anchors to unknown model run "
                        f"{mapping.get('model_run_id')!r}",
                    ))
                elif anchor_id != mapping.get("model_run_id"):
                    violations.append(_rule(
                        "report:claim-anchor",
                        f"claim {mapping.get('claim_id')} has anchor_id={anchor_id!r} "
                        f"but model_run_id={mapping.get('model_run_id')!r}; they must match",
                    ))
                else:
                    model_run = next((m for m in derivatives.get("model_runs", []) or []
                                      if m.get("model_run_id") == mapping.get("model_run_id")), {})
                    # field_path is rooted at the ModelRun (convention: "results.xxx").
                    if not _field_path_exists(model_run, mapping.get("field_path")):
                        violations.append(_rule(
                            "report:claim-field-path",
                            f"claim {mapping.get('claim_id')} field_path "
                            f"{mapping.get('field_path')!r} does not resolve inside "
                            f"model run {mapping.get('model_run_id')} results",
                        ))
            elif anchor_type == "EVIDENCE":
                if anchor_id not in evidence_ids:
                    violations.append(_rule(
                        "report:claim-anchor",
                        f"claim {mapping.get('claim_id')} anchors to unknown evidence "
                        f"{anchor_id!r}",
                    ))
            elif anchor_type == "RISK_PATH":
                if anchor_id not in risk_path_ids:
                    violations.append(_rule(
                        "report:claim-anchor",
                        f"claim {mapping.get('claim_id')} anchors to unknown risk path "
                        f"{anchor_id!r}",
                    ))
            elif anchor_type == "CASE_RECORD":
                if anchor_id not in case_record_ids:
                    violations.append(_rule(
                        "report:claim-anchor",
                        f"claim {mapping.get('claim_id')} anchors to unknown case record "
                        f"{anchor_id!r}",
                    ))

        # Every proposal must carry exactly one branch status (A review P0 3.2).
        if derivatives is not None:
            counted = {}
            for status in report.get("branch_statuses", []) or []:
                counted[status.get("proposal_id")] = counted.get(status.get("proposal_id"), 0) + 1
            for proposal_id in proposal_ids:
                if counted.get(proposal_id, 0) != 1:
                    violations.append(_rule(
                        "report:branch-coverage",
                        f"proposal {proposal_id!r} has {counted.get(proposal_id, 0)} "
                        f"branch status entries, exactly 1 required",
                    ))

    violations.extend(_check_envelopes_match(bundles))

    # Chain bundle ids must be pairwise distinct (A review P0 3.3): a report
    # linking "to itself" must not pass.
    bundle_ids = [b.get("bundle_id") for b in bundles if b.get("bundle_id") is not None]
    if len(bundle_ids) != len(set(bundle_ids)):
        violations.append(_rule(
            "envelope:bundle_id-unique",
            f"chain bundle ids are not pairwise distinct: {bundle_ids}",
        ))
    return violations
