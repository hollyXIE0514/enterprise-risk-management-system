"""One-message worker; live sources remain closed until authorized."""

from redis.exceptions import ResponseError
from uuid import uuid4
from threading import Event, Thread
from dataclasses import asdict

from .sources import LiveSource, SourceResult, SourceUnavailable
from .riskcase_gate import assess_riskcase_gate
from .user_risk_evidence import packet_from_user_evidence
from .source_rights import SourceUseDenied
from .stage_pipeline import StageSuspended, StageSpec
from .bundle_contract import ContractViolation, check_chain

_TERMINAL_STATUSES = {"NEED_MORE_DATA", "SYSTEM_ERROR", "IDENTITY_AMBIGUOUS",
                      "REPORT_READY", "VALIDATION_FAILED"}


class RunWorker:
    def __init__(self, repository, redis_client, stream_name: str, group_name: str, worker_id: str,
                 stage_work=None, lease_seconds: int = 30, heartbeat_interval_seconds: float = 10,
                 snapshot_store=None, stage_pipeline: list[StageSpec] | None = None,
                 serves_mode: str | None = None, accounting_submitter=None):
        self.repository = repository
        self.redis = redis_client
        self.stream_name = stream_name
        self.group_name = f"{group_name}:{serves_mode}" if serves_mode else group_name
        self.serves_mode = serves_mode
        self.worker_id = worker_id
        self.stage_work = stage_work or (lambda run: LiveSource().load(run.company_name))
        self.lease_seconds = lease_seconds
        self.heartbeat_interval_seconds = heartbeat_interval_seconds
        self.snapshot_store = snapshot_store
        self.stage_pipeline = stage_pipeline
        self.accounting_submitter = accounting_submitter
        try:
            self.redis.xgroup_create(stream_name, self.group_name, id="0", mkstream=True)
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def process_once(self) -> str | None:
        batches = self.redis.xreadgroup(self.group_name, self.worker_id, {self.stream_name: ">"}, count=1, block=100)
        if not batches:
            return None
        _, messages = batches[0]
        message_id, fields = messages[0]
        return self._handle(message_id, fields, recovered=False)

    def recover_once(self, min_idle_ms: int = 30000) -> str | None:
        _, messages, *_ = self.redis.xautoclaim(self.stream_name, self.group_name, self.worker_id, min_idle_ms, count=1)
        if not messages:
            return None
        message_id, fields = messages[0]
        return self._handle(message_id, fields, recovered=True)

    def _handle(self, message_id: str, fields: dict, *, recovered: bool) -> str:
        task_id = fields["task_id"]
        generation_id = fields["generation_id"]
        run = self.repository.get(task_id)
        if run is None or run.generation_id != generation_id:
            self.redis.xack(self.stream_name, self.group_name, message_id)
            return "stale"
        # Mechanical mode isolation: every mode has its own consumer group, so
        # acking a cross-mode message here never starves the matching worker.
        if self.serves_mode and run.run_mode != self.serves_mode:
            self.redis.xack(self.stream_name, self.group_name, message_id)
            return "mode-skipped"
        if run.status in _TERMINAL_STATUSES:
            self.redis.xack(self.stream_name, self.group_name, message_id)
            return "duplicate"
        lease_token = uuid4().hex
        if run.status == "CREATED":
            if not self.repository.claim_created(task_id, generation_id, self.worker_id,
                                                 lease_seconds=self.lease_seconds, input_hash=run.input_hash,
                                                 lease_token=lease_token):
                return "busy"
        elif run.status == "RESEARCHING":
            if not self.repository.reclaim_expired(task_id, generation_id, self.worker_id,
                                                   lease_seconds=self.lease_seconds, input_hash=run.input_hash,
                                                   lease_token=lease_token):
                return "busy"
        else:
            return "busy"
        stop = Event()
        lost = Event()

        def heartbeat() -> None:
            while not stop.wait(self.heartbeat_interval_seconds):
                try:
                    renewed = self.repository.renew_lease(task_id, generation_id, self.worker_id,
                                                          lease_token, run.input_hash, self.lease_seconds)
                except Exception:
                    renewed = False
                if not renewed:
                    lost.set()
                    return

        thread = Thread(target=heartbeat, daemon=True)
        thread.start()
        source_result = None
        gap_code = "LIVE_SOURCE_UNAVAILABLE"
        source_error = False
        try:
            try:
                source_result = self.stage_work(run)
            except SourceUnavailable:
                pass
            except SourceUseDenied:
                gap_code = "SOURCE_USE_NOT_AUTHORIZED"
            except Exception:
                source_error = True
        finally:
            stop.set()
            thread.join()
        if lost.is_set():
            return "busy"
        if source_error:
            if not self.repository.finish_system_error(task_id, generation_id, self.worker_id,
                                                       input_hash=run.input_hash, lease_token=lease_token):
                return "busy"
            self.redis.xack(self.stream_name, self.group_name, message_id)
            return "processed"
        snapshot_ref = None
        if isinstance(source_result, SourceResult):
            if source_result.demo_only and run.run_mode != "demo":
                gap_code = "DEMO_NOT_REQUESTED"
                source_result = None
            else:
                gap_code = "DEMO_ONLY_SOURCE" if source_result.demo_only else "RISK_PATH_NOT_EVALUATED"
                if source_result.demo_only and self.snapshot_store is not None:
                    try:
                        snapshot_ref = asdict(self.snapshot_store.write_demo(task_id, generation_id,
                                                                             source_result))
                    except Exception:
                        if not self.repository.finish_system_error(task_id, generation_id, self.worker_id,
                                                                   input_hash=run.input_hash,
                                                                   lease_token=lease_token,
                                                                   gap_code="SOURCE_SNAPSHOT_ERROR"):
                            return "busy"
                        self.redis.xack(self.stream_name, self.group_name, message_id)
                        return "processed"
        user_evidence = self.repository.user_risk_evidence(task_id, generation_id)
        packet = packet_from_user_evidence(run, user_evidence) if user_evidence else None
        gate = assess_riskcase_gate(run, source_result, packet)
        if gate.eligible and user_evidence:
            gap_code = "RISKCASE_REVIEW_PENDING"
        if self.stage_pipeline is not None:
            return self._run_pipeline(run, lease_token, message_id)
        if not self.repository.finish_need_more_data(task_id, generation_id, self.worker_id, input_hash=run.input_hash,
                                                     lease_token=lease_token, gap_code=gap_code,
                                                     source_checkpoint=asdict(source_result) if isinstance(source_result, SourceResult) else None,
                                                     riskcase_gate=asdict(gate),
                                                     snapshot_ref=snapshot_ref):
            return "busy"
        self.redis.xack(self.stream_name, self.group_name, message_id)
        return "processed"

    def _run_pipeline(self, run, lease_token: str, message_id: str) -> str:
        task_id = run.task_id
        generation_id = run.generation_id
        expected_status = "RESEARCHING"
        produced: dict[str, dict] = {}
        for spec in self.stage_pipeline:
            try:
                doc, _ = spec.fn(run, dict(produced))
            except StageSuspended as exc:
                # Legitimate non-success stage result: keep the bundle for audit,
                # stop the task with the explainable gap code.
                if not self.repository.record_stage_gap(
                    task_id, generation_id, self.worker_id, lease_token, run.input_hash,
                    expected_status, exc.gap_code,
                    stage_key=spec.stage_key, collection=spec.collection, gap_doc=exc.bundle_doc,
                ):
                    return "busy"
                self.redis.xack(self.stream_name, self.group_name, message_id)
                return "processed"
            violations = self._chain_violations(doc, produced)
            if violations:
                # Invalid bundles are never persisted; the violation report is.
                report = {"kind": "ContractViolationReport", "stage_key": spec.stage_key,
                          "violations": [str(v) for v in violations]}
                if not self.repository.record_stage_gap(
                    task_id, generation_id, self.worker_id, lease_token, run.input_hash,
                    expected_status, "CONTRACT_MISMATCH", terminal_status="VALIDATION_FAILED",
                    report_status="REPORT_BLOCKED",
                    stage_key=spec.stage_key, collection=spec.collection, gap_doc=report,
                ):
                    return "busy"
                self.redis.xack(self.stream_name, self.group_name, message_id)
                return "processed"
            if not self.repository.submit_stage_bundle(
                task_id, generation_id, self.worker_id, lease_token, run.input_hash,
                expected_status, spec.next_status,
                stage_key=spec.stage_key, collection=spec.collection, doc=doc,
            ):
                return "busy"
            produced[doc["kind"]] = doc
            expected_status = spec.next_status
        report_doc = produced.get("DerivReportResult")
        ready = report_doc is not None and report_doc.get("report_status") == "REPORT_READY" \
            and "BLOCKING" not in (report_doc.get("validation_results") or [])
        if not self.repository.submit_stage_bundle(
            task_id, generation_id, self.worker_id, lease_token, run.input_hash,
            expected_status, "REPORT_READY" if ready else "VALIDATION_FAILED",
            terminal=True, report_status="REPORT_READY" if ready else "REPORT_BLOCKED",
        ):
            return "busy"
        if ready and self.accounting_submitter is not None:
            # Downstream hedge-accounting submission. Failures are recorded on
            # the run as accounting statuses; they never roll back the report
            # terminal state or affect this acknowledgement.
            try:
                self.accounting_submitter(run, produced)
            except Exception:
                self.repository.record_accounting_result(
                    task_id, generation_id, run.input_hash, "SERVICE_UNAVAILABLE",
                    gaps=[{"path": "accounting_service", "issue": "SUBMITTER_ERROR"}],
                )
        self.redis.xack(self.stream_name, self.group_name, message_id)
        return "processed"

    @staticmethod
    def _chain_violations(doc: dict, produced: dict) -> list[ContractViolation]:
        case = produced.get("CaseAnalysisBundle")
        if doc.get("kind") == "CaseAnalysisBundle":
            if (doc.get("outcome") or "SUCCESS") != "SUCCESS":
                # Non-success bundles are handled by StageSuspended; reaching
                # here means a stage returned one without declaring the gap.
                return [ContractViolation("link:case_outcome",
                                          "stage returned a non-success bundle without StageSuspended")]
            return check_chain(doc)
        derivatives = produced.get("DerivativesBundle")
        if doc.get("kind") == "DerivativesBundle":
            return check_chain(case, doc)
        return check_chain(case, derivatives, doc)
