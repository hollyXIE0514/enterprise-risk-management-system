"""Outbound hedge-accounting integration.

The base platform acts as the orchestrator for the downstream hedge-accounting
agent: once a run reaches ``REPORT_READY`` the assembled bundles are submitted
to the accounting service's ``POST /api/bundles/import``. This module holds the
payload assembly (pure functions), the HTTP client (transport injectable for
tests) and the submission orchestration. Import discipline: the accounting
service performs its own validation, so this layer only pre-checks the
conditions that the server hard-rejects on, and never derives numbers of its
own; demo runs keep their ``demo_only`` marker end to end.

Known server gaps (documented in docs/d0/hedge-accounting-integration.md):
the service does not read ``Idempotency-Key``/``X-Actor-Id`` headers and
rejects duplicate imports with 400 instead of returning existing relations,
so the base enforces idempotency via the unique ``(task_id, generation_id)``
submission record.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

TERMS_FIELDS = ("contract_id", "notional", "currency", "start", "end", "counterparty", "credit_rating")
QUANTITY_TOLERANCE = 1e-4

# Base-side pre-checks mirror the accounting server's hard rejections; soft
# conditions (branch status, valuation coverage) travel as warnings.
_HARD_CHECKS = "hard"
_SOFT_CHECKS = "soft"

ACTION_ROLES = {
    "approve": "reviewer",
    "entries_review": "reviewer",
    "close": "reviewer",
    "test": "accountant",
    "entries": "accountant",
}
ACTION_PATHS = {
    "approve": "/api/relations/{id}/approve",
    "test": "/api/relations/{id}/test",
    "entries": "/api/relations/{id}/entries",
    "entries_review": "/api/relations/{id}/entries/review",
    "close": "/api/closing/close",
}


def _num(field) -> object:
    """Read a quantity from either a plain number or a ``{value, unit}`` field."""
    if isinstance(field, dict):
        return field.get("value")
    return field


def _gap(path: str, issue: str) -> dict:
    return {"path": path, "issue": issue}


def accounting_input_report(case_doc: dict | None, derivatives_doc: dict | None) -> tuple[list[dict], list[dict]]:
    """Pre-check the bundles against the accounting import contract.

    Returns ``(hard_gaps, warnings)``. Hard gaps mean the server would reject
    the import; the caller must not send the payload. Warnings are recorded
    but do not block submission.
    """
    hard: list[dict] = []
    soft: list[dict] = []
    if case_doc is None:
        hard.append(_gap("case", "CASE_BUNDLE_MISSING"))
        return hard, soft
    if (case_doc.get("outcome") or "SUCCESS") != "SUCCESS":
        hard.append(_gap("case.outcome", "CASE_NOT_SUCCESS"))
    if case_doc.get("identity_status") != "CONFIRMED":
        hard.append(_gap("case.identity_status", "ENTITY_NOT_CONFIRMED"))
    if not case_doc.get("risk_paths"):
        hard.append(_gap("case.risk_paths", "RISK_PATHS_MISSING"))
    for field in ("company_id", "company_name"):
        if not case_doc.get(field):
            hard.append(_gap(f"case.{field}", "FIELD_MISSING"))

    if derivatives_doc is None:
        hard.append(_gap("derivatives", "DERIVATIVES_BUNDLE_MISSING"))
        return hard, soft
    if case_doc.get("bundle_id") and derivatives_doc.get("case_bundle_id") != case_doc.get("bundle_id"):
        hard.append(_gap("derivatives.case_bundle_id", "LINK_MISMATCH"))
    if (case_doc.get("generation_id") and derivatives_doc.get("generation_id")
            and case_doc["generation_id"] != derivatives_doc["generation_id"]):
        hard.append(_gap("derivatives.generation_id", "GENERATION_MISMATCH"))

    exposures = derivatives_doc.get("exposures") or []
    if not exposures:
        hard.append(_gap("derivatives.exposures", "EXPOSURES_MISSING"))
    for index, exposure in enumerate(exposures):
        prefix = f"derivatives.exposures[{index}]"
        open_quantity = _num(exposure.get("open_quantity"))
        if open_quantity is None:
            hard.append(_gap(f"{prefix}.open_quantity", "OPEN_QUANTITY_MISSING"))
            continue
        locked_quantity = _num(exposure.get("locked_quantity")) or 0
        quantity = _num(exposure.get("quantity"))
        if quantity is None:
            hard.append(_gap(f"{prefix}.quantity", "QUANTITY_MISSING"))
            continue
        try:
            if abs(float(quantity) - (float(locked_quantity) + float(open_quantity))) > QUANTITY_TOLERANCE:
                hard.append(_gap(f"{prefix}.quantity", "RECONCILIATION_MISMATCH"))
        except (TypeError, ValueError):
            hard.append(_gap(f"{prefix}.quantity", "QUANTITY_NOT_NUMERIC"))
            continue
        unreconciled = _num(exposure.get("unreconciled_quantity"))
        if unreconciled is None:
            hard.append(_gap(f"{prefix}.unreconciled_quantity", "UNRECONCILED_MISSING"))
        elif abs(float(unreconciled)) > QUANTITY_TOLERANCE:
            hard.append(_gap(f"{prefix}.unreconciled_quantity", "UNRECONCILED_NOT_ZERO"))
        if float(open_quantity) - float(_num(exposure.get("hedge_existing")) or 0) <= 0:
            hard.append(_gap(f"{prefix}.open_quantity", "NO_OPEN_AFTER_EXISTING_HEDGE"))

    proposals = derivatives_doc.get("proposals") or []
    if not proposals:
        hard.append(_gap("derivatives.proposals", "PROPOSALS_MISSING"))
    for index, proposal in enumerate(proposals):
        prefix = f"derivatives.proposals[{index}]"
        if proposal.get("branch_status") != "QUANTIFIED":
            soft.append(_gap(f"{prefix}.branch_status", "BRANCH_NOT_QUANTIFIED"))
        terms = proposal.get("contract_terms")
        if not isinstance(terms, dict):
            hard.append(_gap(f"{prefix}.contract_terms", "CONTRACT_TERMS_MISSING"))
            continue
        for field in TERMS_FIELDS:
            if terms.get(field) in (None, ""):
                hard.append(_gap(f"{prefix}.contract_terms.{field}", "CONTRACT_TERMS_FIELD_MISSING"))
        for run in derivatives_doc.get("model_runs") or []:
            if run.get("model_run_id") == proposal.get("model_run_id"):
                if run.get("validation_status") != "CHECKED":
                    soft.append(_gap(f"{prefix}.model_run_id", "MODEL_RUN_NOT_CHECKED"))
                results = run.get("results") or {}
                if "instrument_fv" not in results or "hedged_pv" not in results:
                    soft.append(_gap(f"{prefix}.model_run_id", "VALUATION_PENDING_IMPORT"))
                break
    return hard, soft


def build_accounting_payload(task_id: str, case_doc: dict, derivatives_doc: dict,
                             report_doc: dict | None) -> dict:
    """Assemble the import body. No field is invented here; bundles pass as-is.

    Mongo 读取的文档可能带 datetime 等不可序列化对象，先做 JSON 安全化往返
    （default=str），保证 HTTP 层可编码。
    """
    def _safe(doc):
        return json.loads(json.dumps(doc, ensure_ascii=False, default=str))
    return {"taskId": task_id, "case": _safe(case_doc), "derivatives": _safe(derivatives_doc),
            "report": _safe(report_doc) if report_doc else None}


def _default_transport(method: str, url: str, body: dict | None, headers: dict, timeout: float):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read() or b"{}"
            return response.status, json.loads(payload)
    except urllib.error.HTTPError as exc:
        payload = exc.read() or b"{}"
        try:
            parsed = json.loads(payload)
        except ValueError:
            parsed = {"error": "NON_JSON_ERROR_BODY"}
        return exc.code, parsed


class AccountingClient:
    """HTTP client for the hedge-accounting agent.

    The server issues bearer tokens via ``/api/login`` (8h expiry) and splits
    write/approval into accountant and reviewer roles; tokens are cached per
    role and refreshed once on a 401. ``transport`` is injectable so tests can
    stub the wire without a live service.
    """

    def __init__(self, base_url: str, accountant: tuple[str, str], reviewer: tuple[str, str],
                 timeout: float = 10.0, admin: tuple[str, str] | None = None, transport=None):
        self.base_url = base_url.rstrip("/")
        self.credentials = {"accountant": accountant, "reviewer": reviewer}
        if admin is not None:
            self.credentials["admin"] = admin
        self.timeout = timeout
        self.transport = transport or _default_transport
        self._tokens: dict[str, str] = {}

    def login(self, role: str) -> str:
        username, password = self.credentials[role]
        status, body = self.transport("POST", f"{self.base_url}/api/login",
                                      {"username": username, "password": password}, {}, self.timeout)
        if status != 200 or not body.get("token"):
            raise RuntimeError("ACCOUNTING_LOGIN_FAILED")
        self._tokens[role] = body["token"]
        return self._tokens[role]

    def _request(self, role: str, method: str, path: str, body: dict | None = None,
                 *, relogin: bool = True) -> tuple[int, dict]:
        if role not in self._tokens:
            self.login(role)
        status, payload = self.transport(method, f"{self.base_url}{path}", body,
                                         {"Authorization": f"Bearer {self._tokens[role]}"}, self.timeout)
        if status == 401 and relogin:
            self._tokens.pop(role, None)
            return self._request(role, method, path, body, relogin=False)
        return status, payload

    def set_mode(self, mode: str = "connected") -> dict:
        status, payload = self._request("admin", "POST", "/api/mode", {"mode": mode})
        if status != 200:
            raise RuntimeError("ACCOUNTING_MODE_SWITCH_FAILED")
        return payload

    def import_bundle(self, payload: dict) -> tuple[int, dict]:
        return self._request("accountant", "POST", "/api/bundles/import", payload)

    def relation_action(self, action: str, relation_id: str | None = None,
                        body: dict | None = None) -> tuple[int, dict]:
        if action not in ACTION_PATHS:
            raise ValueError("ACCOUNTING_ACTION_UNKNOWN")
        role = ACTION_ROLES[action]
        path = ACTION_PATHS[action].format(id=relation_id)
        return self._request(role, "POST", path, body or {})

    def export_bundles(self, relation_ids: list[str] | None = None) -> tuple[int, dict]:
        body = {"relationIds": relation_ids} if relation_ids is not None else {}
        return self._request("accountant", "POST", "/api/bundles/export", body)


def submit_accounting(repository, client: AccountingClient | None, run, produced: dict) -> dict | None:
    """Submit the terminal bundles to the accounting service.

    Idempotent on the base side: the unique ``(task_id, generation_id)``
    submission record makes repeat calls no-ops. Returns the stored record, or
    ``None`` when submission was already recorded (or nothing to submit).
    A client failure never raises; it is recorded as ``SERVICE_UNAVAILABLE``
    and the run's report terminal state is left untouched.
    """
    if client is None:
        return None
    if repository.accounting_result(run.task_id, run.generation_id) is not None:
        return None
    case_doc = produced.get("CaseAnalysisBundle")
    derivatives_doc = produced.get("DerivativesBundle")
    if case_doc is None or derivatives_doc is None:
        return None
    hard_gaps, warnings = accounting_input_report(case_doc, derivatives_doc)
    if hard_gaps:
        record = _record(repository, run, "INPUT_BLOCKED", gaps=hard_gaps, warnings=warnings)
    else:
        payload = build_accounting_payload(run.task_id, case_doc, derivatives_doc,
                                           produced.get("DerivReportResult"))
        try:
            status, response = client.import_bundle(payload)
        except Exception:
            return _record(repository, run, "SERVICE_UNAVAILABLE",
                           gaps=[{"path": "accounting_service", "issue": "SERVICE_UNREACHABLE"}])
        if status in (200, 201) and response.get("duplicate"):
            record = _record(repository, run, "IMPORTED",
                             relation_ids=[item.get("relationId") for item in response.get("relations") or []],
                             accounting_bundle_id=response.get("bundleId"), batch_id=response.get("batchId"),
                             gaps=response.get("gaps") or [], warnings=warnings,
                             response={"status": response.get("status"), "duplicate": True})
        elif status in (200, 201):
            relations = response.get("relations") or []
            record = _record(repository, run, "IMPORTED",
                             relation_ids=[item.get("relationId") for item in relations],
                             accounting_bundle_id=response.get("bundleId"), batch_id=response.get("batchId"),
                             gaps=response.get("gaps") or [], warnings=warnings,
                             response={"status": response.get("status")})
        elif status == 400 and ("已存在" in str(response) or "已导入" in str(response)):
            record = _record(repository, run, "IMPORTED",
                             warnings=[_gap("accounting_service", "DUPLICATE_REJECTED_BY_SERVER")],
                             response={"error": response})
        else:
            record = _record(repository, run, "SERVICE_UNAVAILABLE",
                             gaps=[{"path": "accounting_service", "issue": f"HTTP_{status}"}],
                             response={"error": response})
    return record


def _record(repository, run, status: str, *, relation_ids=None, accounting_bundle_id=None,
            batch_id=None, gaps=None, warnings=None, response=None) -> dict | None:
    return repository.record_accounting_result(
        run.task_id, run.generation_id, run.input_hash, status,
        relation_ids=relation_ids, accounting_bundle_id=accounting_bundle_id,
        batch_id=batch_id, gaps=gaps or [], warnings=warnings or [],
        demo_only=run.run_mode == "demo", response=response,
    )


def client_from_env() -> AccountingClient | None:
    """Build a client from ``HEDGE_ACCOUNTING_*`` environment variables.

    Returns ``None`` when no base URL is configured: the accounting stage is
    then simply not assembled, without errors or silent fallbacks.
    """
    base_url = os.environ.get("HEDGE_ACCOUNTING_BASE_URL", "").strip()
    if not base_url:
        return None
    timeout = float(os.environ.get("HEDGE_ACCOUNTING_TIMEOUT_SECONDS", "10"))
    accountant = (os.environ.get("HEDGE_ACCOUNTING_ACCOUNTANT_USERNAME", "chenke"),
                  os.environ.get("HEDGE_ACCOUNTING_ACCOUNTANT_PASSWORD", "demo1234"))
    reviewer = (os.environ.get("HEDGE_ACCOUNTING_REVIEWER_USERNAME", "wangmin"),
                os.environ.get("HEDGE_ACCOUNTING_REVIEWER_PASSWORD", "demo1234"))
    admin_user = os.environ.get("HEDGE_ACCOUNTING_ADMIN_USERNAME", "").strip()
    admin = (admin_user, os.environ.get("HEDGE_ACCOUNTING_ADMIN_PASSWORD", "")) if admin_user else None
    return AccountingClient(base_url, accountant, reviewer, timeout=timeout, admin=admin)
