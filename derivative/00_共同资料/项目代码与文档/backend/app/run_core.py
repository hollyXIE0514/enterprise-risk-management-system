"""Pure task-generation rules shared by API, repository and worker."""

from dataclasses import dataclass, replace
from hashlib import sha256
import json


class StaleGeneration(ValueError):
    """A worker result refers to superseded task input."""


@dataclass(frozen=True)
class RunSnapshot:
    task_id: str
    company_name: str
    generation_id: str
    input_version: int
    input_hash: str
    status: str = "CREATED"
    report_status: str = "NOT_GENERATED"
    gap_code: str | None = None
    run_mode: str = "live"
    company_id: str | None = None
    identity_status: str = "UNCONFIRMED"
    identity_source_id: str | None = None


_NEXT = {
    "CREATED": {"RESEARCHING"},
    "RESEARCHING": {"ANALYZING", "IDENTITY_AMBIGUOUS", "NEED_MORE_DATA", "SYSTEM_ERROR"},
    "ANALYZING": {"COMPUTING", "REPORT_VERIFYING", "NEED_MORE_DATA", "SYSTEM_ERROR"},
    "COMPUTING": {"REPORT_VERIFYING", "SYSTEM_ERROR"},
    "REPORT_VERIFYING": {"REPORT_READY", "VALIDATION_FAILED", "ANALYZING", "SYSTEM_ERROR"},
}


def _input_hash(payload: dict) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode("utf-8")).hexdigest()


def create_run(company_name: str, *, task_id: str, generation_id: str, run_mode: str = "live") -> RunSnapshot:
    name = company_name.strip()
    if not name or not task_id or not generation_id:
        raise ValueError("company_name, task_id and generation_id are required")
    if run_mode not in {"live", "demo"}:
        raise ValueError("invalid run_mode")
    return RunSnapshot(task_id, name, generation_id, 1,
                       _input_hash({"company_name": name, "run_mode": run_mode}), run_mode=run_mode)


def replace_input(run: RunSnapshot, payload: dict, generation_id: str) -> RunSnapshot:
    name = str(payload.get("company_name", "")).strip()
    if not name or not generation_id or generation_id == run.generation_id:
        raise ValueError("valid company_name and new generation_id are required")
    normalized = {**payload, "company_name": name}
    return RunSnapshot(run.task_id, name, generation_id, run.input_version + 1,
                       _input_hash({**normalized, "run_mode": run.run_mode}), run_mode=run.run_mode)


def attach_user_evidence(run: RunSnapshot, record: dict, generation_id: str) -> RunSnapshot:
    if run.run_mode == "demo":
        raise ValueError("USER_RISK_EVIDENCE_NOT_ALLOWED_IN_DEMO")
    if run.identity_status != "CONFIRMED" or not run.company_id or not run.identity_source_id:
        raise ValueError("ENTITY_NOT_CONFIRMED")
    if not generation_id or generation_id == run.generation_id:
        raise ValueError("INVALID_GENERATION_ID")
    return replace(run, generation_id=generation_id, input_version=run.input_version + 1,
                   input_hash=_input_hash({"company_name": run.company_name, "company_id": run.company_id,
                                           "identity_source_id": run.identity_source_id, "run_mode": run.run_mode,
                                           "user_risk_evidence": {key: record[key] for key in
                                                                  ("commodity", "commodity_role", "period")} | {
                                               "links": [{key: link[key] for key in
                                                          ("support_type", "statement", "premises", "unknowns")}
                                                         for link in record["links"]]}}),
                   status="CREATED", report_status="NOT_GENERATED", gap_code=None)


def confirm_identity(run: RunSnapshot, *, company_id: str, legal_name: str,
                     source_id: str, generation_id: str) -> RunSnapshot:
    if not company_id or not legal_name or not source_id or not generation_id or generation_id == run.generation_id:
        raise ValueError("valid identity and new generation_id are required")
    return RunSnapshot(
        run.task_id, legal_name, generation_id, run.input_version + 1,
        _input_hash({"company_name": legal_name, "company_id": company_id,
                     "identity_source_id": source_id, "run_mode": run.run_mode}),
        run_mode=run.run_mode, company_id=company_id, identity_status="CONFIRMED",
        identity_source_id=source_id,
    )


def resolve_identity(run: RunSnapshot, candidates: tuple) -> RunSnapshot:
    if len(candidates) > 1:
        return replace(run, status="IDENTITY_AMBIGUOUS")
    if not candidates:
        return run
    candidate = candidates[0]
    return replace(
        run, company_name=candidate.legal_name, company_id=candidate.company_id,
        identity_status="CONFIRMED", identity_source_id=candidate.source_id,
        input_hash=_input_hash({"company_name": candidate.legal_name,
                                "company_id": candidate.company_id,
                                "identity_source_id": candidate.source_id,
                                "run_mode": run.run_mode}),
    )


def submit_stage(run: RunSnapshot, generation_id: str, input_hash: str, next_status: str) -> RunSnapshot:
    if generation_id != run.generation_id or input_hash != run.input_hash:
        raise StaleGeneration("stage result belongs to an older input generation")
    if next_status not in _NEXT.get(run.status, set()):
        raise ValueError(f"invalid transition: {run.status} -> {next_status}")
    report_status = "REPORT_READY" if next_status == "REPORT_READY" else run.report_status
    return replace(run, status=next_status, report_status=report_status)
