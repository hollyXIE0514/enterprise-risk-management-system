"""Four-agent assembly orchestrator (M1-FROZEN era).

Receives the upstream agents' delivered bundle files (RiskCase's
CaseAnalysisBundle, Derivative's DerivativesBundle), validates them against
the frozen cross-package contract, persists them on the run's generation, and
hands them to the DerivReport service (file-path based intake). The report
phase then flows into the existing hedge-accounting submission.

Discipline: this module never fabricates bundle content (field ownership
ruling, M1-FROZEN A-4) - it only moves, checks and records. Transport is
injectable so tests run without the DerivReport service.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from .bundle_contract import check_chain

ENVELOPE_FIELDS = ("schema_version", "bundle_id", "task_id", "company_id",
                   "generation_id", "input_version", "input_hash", "producer_node")


class AssemblyError(Exception):
    """Structured assembly failure; carries a stable code for the API layer."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code = code
        self.detail = detail


def load_json_bundle(path: str, expected_kind: str) -> dict:
    file = Path(path)
    if not file.is_file():
        raise AssemblyError("BUNDLE_FILE_MISSING", f"{expected_kind}: {path}")
    try:
        doc = json.loads(file.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise AssemblyError("BUNDLE_NOT_JSON", f"{expected_kind}: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("kind") != expected_kind:
        raise AssemblyError("BUNDLE_KIND_MISMATCH",
                            f"{path}: kind={doc.get('kind') if isinstance(doc, dict) else type(doc).__name__}, "
                            f"expected {expected_kind}")
    missing = [f for f in ENVELOPE_FIELDS if doc.get(f) in (None, "")]
    if missing:
        raise AssemblyError("BUNDLE_ENVELOPE_INCOMPLETE",
                            f"{expected_kind} missing envelope fields: {missing}")
    return doc


def validate_pair(case_doc: dict, derivatives_doc: dict) -> list[str]:
    """Frozen cross-package contract: rule ids of every violation (empty = clean)."""
    return [v.rule for v in check_chain(case_doc, derivatives_doc)]


def _default_transport(method: str, url: str, body: dict | None, timeout: float,
                       headers: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json", **(headers or {})})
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


class DerivReportClient:
    """Client for the DerivReport service (file-path intake; injectable transport).

    The service requires a bearer token (JWT, POST /api/auth/login) on write
    routes; the token is fetched lazily and reused.
    """

    def __init__(self, base_url: str, username: str = "orchestrator", password: str = "",
                 timeout: float = 30.0, transport=None):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.timeout = timeout
        self.transport = transport or _default_transport
        self._token: str | None = None

    def login(self) -> str:
        status, body = self.transport("POST", f"{self.base_url}/api/auth/login",
                                      {"username": self.username, "password": self.password}, self.timeout)
        if status != 200 or not body.get("token"):
            raise AssemblyError("DERIVREPORT_LOGIN_FAILED", f"HTTP {status}")
        self._token = body["token"]
        return self._token

    def submit_task(self, task_id: str, case_bundle_path: str, derivative_bundle_path: str) -> tuple[int, dict]:
        if not self._token:
            self.login()
        body = {"task_id": task_id, "case_bundle_path": case_bundle_path,
                "derivative_bundle_path": derivative_bundle_path}
        status, payload = self.transport("POST", f"{self.base_url}/api/tasks", body, self.timeout,
                                        {"Authorization": f"Bearer {self._token}"})
        if status == 401:
            self._token = None
            self.login()
            status, payload = self.transport("POST", f"{self.base_url}/api/tasks", body, self.timeout,
                                            {"Authorization": f"Bearer {self._token}"})
        return status, payload

    def get_task(self, task_ref: str) -> tuple[int, dict]:
        if not self._token:
            self.login()
        return self.transport("GET", f"{self.base_url}/api/tasks/{task_ref}", None, self.timeout,
                              {"Authorization": f"Bearer {self._token}"})


def derivreport_client_from_env() -> DerivReportClient | None:
    base_url = os.environ.get("DERIVREPORT_BASE_URL", "").strip()
    if not base_url:
        return None
    timeout = float(os.environ.get("DERIVREPORT_TIMEOUT_SECONDS", "30"))
    return DerivReportClient(
        base_url,
        username=os.environ.get("DERIVREPORT_USERNAME", "orchestrator"),
        password=os.environ.get("DERIVREPORT_PASSWORD", "assembly-2026"),
        timeout=timeout,
    )


class AssemblyPipeline:
    """Validate -> persist -> dispatch to DerivReport. No content is invented."""

    def __init__(self, repository, derivreport: DerivReportClient | None):
        self.repository = repository
        self.derivreport = derivreport

    def submit(self, run, case_path: str, derivatives_path: str) -> dict:
        """Full hand-off for one run generation. Raises AssemblyError on any gate."""
        if self.derivreport is None:
            raise AssemblyError("DERIVREPORT_NOT_CONFIGURED")
        case_doc = load_json_bundle(case_path, "CaseAnalysisBundle")
        derivatives_doc = load_json_bundle(derivatives_path, "DerivativesBundle")
        # 冻结链身份一致性：包必须属于当前代次与任务（终裁 B-2：schema_version="1.0"）。
        if case_doc.get("generation_id") != run.generation_id or \
                derivatives_doc.get("generation_id") != run.generation_id:
            raise AssemblyError("BUNDLE_GENERATION_MISMATCH",
                                f"bundles carry generation "
                                f"{case_doc.get('generation_id')}/{derivatives_doc.get('generation_id')}, "
                                f"run is {run.generation_id}")
        if case_doc.get("task_id") != run.task_id or derivatives_doc.get("task_id") != run.task_id:
            raise AssemblyError("BUNDLE_TASK_MISMATCH",
                                f"bundles carry task_id "
                                f"{case_doc.get('task_id')}/{derivatives_doc.get('task_id')}, "
                                f"run is {run.task_id}")
        if case_doc.get("schema_version") != "1.0" or derivatives_doc.get("schema_version") != "1.0":
            raise AssemblyError("BUNDLE_SCHEMA_VERSION",
                                f"M1 frozen chain requires schema_version '1.0', got "
                                f"{case_doc.get('schema_version')}/{derivatives_doc.get('schema_version')}")
        violations = validate_pair(case_doc, derivatives_doc)
        if violations:
            raise AssemblyError("CONTRACT_VIOLATIONS", ", ".join(violations))
        if case_doc.get("outcome") not in (None, "SUCCESS"):
            raise AssemblyError("CASE_NOT_SUCCESS", f"outcome={case_doc.get('outcome')!r}")
        if run.identity_status != "CONFIRMED":
            raise AssemblyError("ENTITY_NOT_CONFIRMED")
        persisted = self.repository.ingest_external_bundles(
            run.task_id, run.generation_id, run.input_hash, case_doc, derivatives_doc)
        if not persisted:
            # 已落库（此前 ingest 成功、派发未完成）：允许补派发，不重复落库。
            persisted = True
        status, response = self.derivreport.submit_task(
            run.task_id, case_path, derivatives_path)
        record = {"task_id": run.task_id, "generation_id": run.generation_id,
                  "case_bundle_id": case_doc.get("bundle_id"),
                  "derivatives_bundle_id": derivatives_doc.get("bundle_id"),
                  "derivreport_status": status, "derivreport_response": response}
        self.repository.record_assembly_dispatch(
            run.task_id, run.generation_id, run.input_hash, status, response)
        return record
