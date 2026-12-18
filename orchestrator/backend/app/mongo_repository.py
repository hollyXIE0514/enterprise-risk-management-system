"""MongoDB task persistence with a transactional delivery intent."""

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from pymongo import ASCENDING
from pymongo.errors import DuplicateKeyError

from .run_core import RunSnapshot, attach_user_evidence, confirm_identity, create_run, replace_input, resolve_identity
from .identity import candidates_for_name
from .user_risk_evidence import normalize_user_evidence
from .riskcase_candidate import build_riskcase_candidate
from .source_leads import source_leads_for_run
from .demo_report import build_demo_preview
from .snapshot_store import SnapshotRef, SourceSnapshotStore


class IdempotencyConflict(ValueError):
    """The same request key was reused with different input."""


class MongoRunRepository:
    def __init__(self, database, candidate_resolver=candidates_for_name):
        self.db = database
        self.candidate_resolver = candidate_resolver

    def candidates_for_run(self, run: RunSnapshot) -> tuple:
        return tuple(self.candidate_resolver(run.company_name))

    def ensure_indexes(self) -> None:
        self.db.runs.create_index([("task_id", ASCENDING)], unique=True)
        self.db.runs.create_index([("idempotency_key", ASCENDING)], unique=True)
        self.db.outbox.create_index([("delivered", ASCENDING), ("task_id", ASCENDING)])
        for collection in ("case_analysis_bundles", "derivatives_bundles", "deriv_report_results",
                           "accounting_bundles"):
            self.db[collection].create_index([("task_id", ASCENDING), ("generation_id", ASCENDING)], unique=True)
            self.db[collection].create_index([("bundle_id", ASCENDING)], unique=True)

    def create(self, company_name: str, idempotency_key: str, task_id: str, generation_id: str,
               run_mode: str = "live") -> RunSnapshot:
        if not idempotency_key:
            raise ValueError("idempotency_key is required")
        existing = self.db.runs.find_one({"idempotency_key": idempotency_key})
        if existing:
            return self._same_request(existing, company_name, run_mode)
        run = create_run(company_name, task_id=task_id, generation_id=generation_id, run_mode=run_mode)
        run = resolve_identity(run, self.candidates_for_run(run))
        try:
            with self.db.client.start_session() as session:
                with session.start_transaction():
                    self.db.runs.insert_one({**asdict(run), "idempotency_key": idempotency_key,
                                             "requested_company_name": company_name.strip()}, session=session)
                    self.db.events.insert_one({"_id": f"{task_id}:{generation_id}:created", "task_id": task_id,
                                               "generation_id": generation_id, "status": run.status,
                                               "occurred_at": datetime.now(timezone.utc)}, session=session)
                    if run.status == "CREATED":
                        self.db.outbox.insert_one({"_id": f"{task_id}:{generation_id}:created", "task_id": task_id,
                                                   "generation_id": generation_id, "delivered": False}, session=session)
        except DuplicateKeyError:
            existing = self.db.runs.find_one({"idempotency_key": idempotency_key})
            if existing:
                return self._same_request(existing, company_name, run_mode)
            raise
        return run

    def get(self, task_id: str) -> RunSnapshot | None:
        record = self.db.runs.find_one({"task_id": task_id})
        return self._snapshot(record) if record else None

    def events(self, task_id: str, generation_id: str) -> list[dict]:
        records = list(self.db.events.find({"task_id": task_id, "generation_id": generation_id}))
        order = {"CREATED": 0, "RESEARCHING": 1, "LEASE_RECLAIMED": 2, "ANALYZING": 3,
                 "COMPUTING": 4, "REPORT_VERIFYING": 5, "NEED_MORE_DATA": 6,
                 "VALIDATION_FAILED": 7, "SYSTEM_ERROR": 8, "REPORT_READY": 9,
                 "ACCOUNTING_IMPORTED": 10, "ACCOUNTING_INPUT_BLOCKED": 11,
                 "ACCOUNTING_SERVICE_UNAVAILABLE": 12, "ACCOUNTING_ACTION": 13,
                 "ASSEMBLY_INGESTED": 14, "ASSEMBLY_DISPATCHED": 15}
        records.sort(key=lambda item: (item.get("occurred_at") or datetime.min,
                                       order.get(item["status"], 99), str(item["_id"])))
        return [{"status": item["status"], "generation_id": item["generation_id"],
                 **({"occurred_at": item["occurred_at"].replace(tzinfo=timezone.utc).isoformat()}
                    if "occurred_at" in item else {}),
                 **({"gap_code": item["gap_code"]} if "gap_code" in item else {})} for item in records]

    def source_checkpoint(self, task_id: str, generation_id: str) -> dict | None:
        record = self.db.source_checkpoints.find_one({"task_id": task_id, "generation_id": generation_id})
        if record is None:
            return None
        return {"task_id": task_id, "generation_id": generation_id,
                "input_hash": record["input_hash"], "demo_only": record["demo_only"],
                "quantity": record["quantity"]}

    def demo_report_preview(self, task_id: str) -> dict:
        run = self.get(task_id)
        if run is None:
            raise KeyError(task_id)
        if run.run_mode != "demo":
            raise ValueError("DEMO_MODE_REQUIRED")
        if run.status != "NEED_MORE_DATA" or run.gap_code != "DEMO_ONLY_SOURCE":
            raise ValueError("DEMO_PREVIEW_NOT_READY")
        checkpoint = self.db.source_checkpoints.find_one({"task_id": task_id,
                                                          "generation_id": run.generation_id})
        if checkpoint is None or not isinstance(checkpoint.get("snapshot_ref"), dict):
            raise ValueError("DEMO_PREVIEW_NOT_READY")
        try:
            snapshot = SourceSnapshotStore().read_verified_demo(SnapshotRef(**checkpoint["snapshot_ref"]))
        except (TypeError, ValueError) as exc:
            raise ValueError("DEMO_SNAPSHOT_INVALID") from exc
        if (snapshot.get("company_name") != run.company_name or
                snapshot.get("demo_only") is not True or snapshot.get("quantity") != checkpoint.get("quantity")):
            raise ValueError("DEMO_SNAPSHOT_MISMATCH")
        preview = build_demo_preview(run, {**checkpoint, "quantity": snapshot["quantity"]})
        latest = self.get(task_id)
        if (latest is None or latest.generation_id != run.generation_id or
                latest.input_hash != run.input_hash or latest.input_version != run.input_version):
            raise ValueError("DEMO_PREVIEW_GENERATION_CHANGED")
        return preview

    def riskcase_gate(self, task_id: str, generation_id: str) -> dict | None:
        record = self.db.riskcase_gates.find_one({"task_id": task_id, "generation_id": generation_id})
        if record is None:
            return None
        return {key: value for key, value in record.items() if key != "_id"}

    def user_risk_evidence(self, task_id: str, generation_id: str) -> dict | None:
        record = self.db.user_risk_evidence.find_one({"task_id": task_id, "generation_id": generation_id})
        return {key: value for key, value in record.items() if key != "_id"} if record else None

    def riskcase_candidate(self, task_id: str) -> dict | None:
        run = self.get(task_id)
        if run is None:
            return None
        record = self.user_risk_evidence(task_id, run.generation_id)
        if record is None:
            return None
        candidate = build_riskcase_candidate(run, record)
        review = self.db.riskcase_local_reviews.find_one({"task_id": task_id,
                                                          "generation_id": run.generation_id})
        if review is not None:
            candidate["local_review"] = {key: value for key, value in review.items() if key != "_id"}
            candidate["status"] = ("LOCAL_ACCEPT_RECORDED" if review["decision"] == "ACCEPT_AS_USER_PROVIDED"
                                   else "LOCAL_RETURN_RECORDED")
            candidate["gap_codes"] = (["REVIEWER_AUTHENTICATION_NOT_VERIFIED"]
                                      if review["decision"] == "ACCEPT_AS_USER_PROVIDED"
                                      else ["LOCAL_REVIEW_RETURNED"])
        latest = self.get(task_id)
        if latest is None or latest.generation_id != run.generation_id or latest.input_hash != run.input_hash:
            return None
        return candidate

    def current_audit(self, task_id: str) -> dict:
        run = self.get(task_id)
        if run is None:
            raise KeyError(task_id)
        catalog = source_leads_for_run(run)
        evidence = self.user_risk_evidence(task_id, run.generation_id)
        gate = self.riskcase_gate(task_id, run.generation_id)
        candidate = self.riskcase_candidate(task_id) if evidence is not None else None
        if evidence is not None and candidate is None:
            raise ValueError("AUDIT_GENERATION_CHANGED")
        review = candidate.get("local_review") if candidate else None
        latest = self.get(task_id)
        if (latest is None or latest.generation_id != run.generation_id or
                latest.input_hash != run.input_hash or latest.input_version != run.input_version):
            raise ValueError("AUDIT_GENERATION_CHANGED")
        return {
            "task_id": task_id, "generation_id": run.generation_id,
            "input_version": run.input_version, "input_hash": run.input_hash,
            "run_status": run.status, "report_status": run.report_status,
            "identity": {"status": run.identity_status, "company_id": run.company_id,
                         "source_id": run.identity_source_id},
            "source_catalog": {"catalog_version": catalog["catalog_version"],
                               "status": catalog["status"],
                               "source_ids": [lead["source_id"] for lead in catalog["sources"]],
                               "permissions": {lead["source_id"]: lead["permissions"]
                                               for lead in catalog["sources"]},
                               "gap_codes": catalog["gap_codes"]},
            "user_risk_evidence": ({"source_type": evidence["source_type"],
                                    "verification_status": evidence["verification_status"],
                                    "reference_ids": [link["reference_id"] for link in evidence["links"]]}
                                   if evidence else None),
            "riskcase_gate": ({"structural_eligible": gate["eligible"],
                               "assessment_mode": gate["assessment_mode"],
                               "gap_codes": gate["gap_codes"]} if gate else None),
            "riskcase_candidate": ({"status": candidate["status"], "report_ready": False,
                                    "gap_codes": candidate["gap_codes"]} if candidate else None),
            "local_review": ({"decision": review["decision"], "review_scope": review["review_scope"],
                              "reviewer_authentication": review["reviewer_authentication"],
                              "reviewed_reference_ids": review["reviewed_reference_ids"]}
                             if review else None),
            "events": self.events(task_id, run.generation_id),
        }

    def record_local_risk_review(self, task_id: str, expected_version: int, generation_id: str,
                                 decision: str, reviewer_reference: str, rationale: str) -> dict:
        if decision not in {"ACCEPT_AS_USER_PROVIDED", "RETURN_FOR_CORRECTION"}:
            raise ValueError("INVALID_REVIEW_DECISION")
        if (not isinstance(reviewer_reference, str) or not reviewer_reference.strip() or
                len(reviewer_reference.strip()) > 80 or not isinstance(rationale, str) or
                len(rationale.strip()) < 10 or len(rationale.strip()) > 1000):
            raise ValueError("INVALID_REVIEW_RECORD")
        with self.db.client.start_session() as session:
            with session.start_transaction():
                record = self.db.runs.find_one({"task_id": task_id}, session=session)
                if record is None:
                    raise KeyError(task_id)
                if record["input_version"] != expected_version:
                    raise ValueError("INPUT_VERSION_CONFLICT")
                if record["generation_id"] != generation_id:
                    raise ValueError("REVIEW_GENERATION_CONFLICT")
                evidence = self.db.user_risk_evidence.find_one({"task_id": task_id,
                                                               "generation_id": generation_id}, session=session)
                if evidence is None:
                    raise ValueError("USER_RISK_EVIDENCE_NOT_READY")
                candidate = build_riskcase_candidate(self._snapshot(record), evidence)
                gate = self.db.riskcase_gates.find_one({"task_id": task_id,
                                                       "generation_id": generation_id}, session=session)
                if (gate is None or gate.get("input_hash") != record["input_hash"] or
                        not gate.get("eligible") or record["status"] != "NEED_MORE_DATA"):
                    raise ValueError("RISKCASE_GATE_NOT_READY")
                if self.db.riskcase_local_reviews.find_one({"task_id": task_id,
                                                            "generation_id": generation_id}, session=session):
                    raise ValueError("REVIEW_ALREADY_RECORDED")
                now = datetime.now(timezone.utc)
                review = {"task_id": task_id, "generation_id": generation_id,
                          "input_version": expected_version, "input_hash": record["input_hash"],
                          "company_id": candidate["company_id"],
                          "reviewed_reference_ids": [link["input_reference_id"] for link in candidate["links"]],
                          "review_scope": "USER_RISK_PATH_ONLY", "decision": decision,
                          "reviewer_reference": reviewer_reference.strip(),
                          "reviewer_authentication": "NOT_VERIFIED", "rationale": rationale.strip(),
                          "occurred_at": now}
                result = self.db.runs.update_one(
                    {"task_id": task_id, "input_version": expected_version,
                     "generation_id": generation_id, "input_hash": record["input_hash"]},
                    {"$set": {"last_local_review_generation_id": generation_id}}, session=session)
                if result.modified_count != 1:
                    raise ValueError("INPUT_VERSION_CONFLICT")
                self.db.riskcase_local_reviews.insert_one({"_id": f"{task_id}:{generation_id}:local-review",
                                                           **review}, session=session)
                self.db.events.insert_one({"_id": f"{task_id}:{generation_id}:local-review",
                                           "task_id": task_id, "generation_id": generation_id,
                                           "status": "RISKCASE_LOCAL_REVIEW_RECORDED",
                                           "decision": decision, "occurred_at": now}, session=session)
        return review

    def submit_user_risk_evidence(self, task_id: str, expected_version: int, payload: dict,
                                  generation_id: str, require_status: str | None = None) -> RunSnapshot:
        record_data = normalize_user_evidence(payload, task_id, generation_id)
        with self.db.client.start_session() as session:
            with session.start_transaction():
                record = self.db.runs.find_one({"task_id": task_id}, session=session)
                if record is None:
                    raise KeyError(task_id)
                if record["input_version"] != expected_version:
                    raise ValueError("INPUT_VERSION_CONFLICT")
                if require_status is not None and record["status"] != require_status:
                    raise ValueError("RUN_NOT_RETRYABLE")
                updated = attach_user_evidence(self._snapshot(record), record_data, generation_id)
                fields = asdict(updated)
                fields.pop("gap_code")
                result = self.db.runs.update_one(
                    {"task_id": task_id, "input_version": expected_version},
                    {"$set": fields, "$unset": {"gap_code": "", "lease_owner": "", "lease_expires": "",
                                                 "lease_token": "", "last_local_review_generation_id": ""}}, session=session)
                if result.modified_count != 1:
                    raise ValueError("INPUT_VERSION_CONFLICT")
                self.db.user_risk_evidence.insert_one({"_id": f"{task_id}:{generation_id}:user-risk",
                                                       **record_data, "input_hash": updated.input_hash,
                                                       "company_id": updated.company_id,
                                                       "company_name": updated.company_name,
                                                       "occurred_at": datetime.now(timezone.utc)}, session=session)
                self.db.events.insert_one({"_id": f"{task_id}:{generation_id}:created", "task_id": task_id,
                                           "generation_id": generation_id, "status": "CREATED",
                                           "input_hash": updated.input_hash,
                                           "occurred_at": datetime.now(timezone.utc)}, session=session)
                self.db.outbox.insert_one({"_id": f"{task_id}:{generation_id}:created", "task_id": task_id,
                                           "generation_id": generation_id, "delivered": False}, session=session)
        return updated

    def update_input(self, task_id: str, expected_version: int, payload: dict | None,
                     generation_id: str, require_status: str | None = None) -> RunSnapshot:
        with self.db.client.start_session() as session:
            with session.start_transaction():
                record = self.db.runs.find_one({"task_id": task_id}, session=session)
                if record is None:
                    raise KeyError(task_id)
                if record["input_version"] != expected_version:
                    raise ValueError("INPUT_VERSION_CONFLICT")
                if require_status is not None and record["status"] != require_status:
                    raise ValueError("RUN_NOT_RETRYABLE")
                if payload is None:
                    payload = {"company_name": record["company_name"]}
                updated = replace_input(self._snapshot(record), payload, generation_id)
                updated = resolve_identity(updated, self.candidates_for_run(updated))
                updated_fields = asdict(updated)
                updated_fields.pop("gap_code")
                result = self.db.runs.update_one(
                    {"task_id": task_id, "input_version": expected_version},
                    {"$set": {**updated_fields, "input_payload": payload},
                     "$unset": {"lease_owner": "", "lease_expires": "", "lease_token": "", "gap_code": "",
                                "last_local_review_generation_id": ""}},
                    session=session,
                )
                if result.modified_count != 1:
                    raise ValueError("INPUT_VERSION_CONFLICT")
                self.db.events.insert_one(
                    {"_id": f"{task_id}:{generation_id}:created", "task_id": task_id,
                     "generation_id": generation_id, "status": updated.status, "input_hash": updated.input_hash,
                     "occurred_at": datetime.now(timezone.utc)},
                    session=session,
                )
                if updated.status == "CREATED":
                    self.db.outbox.insert_one(
                        {"_id": f"{task_id}:{generation_id}:created", "task_id": task_id,
                         "generation_id": generation_id, "delivered": False},
                        session=session,
                    )
        return updated

    def retry_run(self, task_id: str, expected_version: int, generation_id: str) -> RunSnapshot:
        run = self.get(task_id)
        if run is None:
            raise KeyError(task_id)
        prior = self.user_risk_evidence(task_id, run.generation_id)
        if prior is not None:
            payload = {key: prior[key] for key in ("commodity", "commodity_role", "period")}
            payload["links"] = [{key: link[key] for key in
                                  ("support_type", "statement", "premises", "unknowns")}
                                 for link in prior["links"]]
            return self.submit_user_risk_evidence(task_id, expected_version, payload, generation_id,
                                                  require_status="SYSTEM_ERROR")
        return self.update_input(task_id, expected_version, None, generation_id,
                                 require_status="SYSTEM_ERROR")

    def confirm_company(self, task_id: str, expected_version: int,
                        company_id: str, generation_id: str) -> RunSnapshot:
        with self.db.client.start_session() as session:
            with session.start_transaction():
                record = self.db.runs.find_one({"task_id": task_id}, session=session)
                if record is None:
                    raise KeyError(task_id)
                if record["input_version"] != expected_version:
                    raise ValueError("INPUT_VERSION_CONFLICT")
                if record["status"] != "IDENTITY_AMBIGUOUS":
                    raise ValueError("IDENTITY_NOT_AMBIGUOUS")
                candidate = next((candidate for candidate in self.candidates_for_run(self._snapshot(record))
                                  if candidate.company_id == company_id), None)
                if candidate is None:
                    raise ValueError("CANDIDATE_NOT_FOUND")
                confirmed = confirm_identity(self._snapshot(record), company_id=candidate.company_id,
                                             legal_name=candidate.legal_name, source_id=candidate.source_id,
                                             generation_id=generation_id)
                fields = asdict(confirmed)
                fields.pop("gap_code")
                result = self.db.runs.update_one(
                    {"task_id": task_id, "input_version": expected_version},
                    {"$set": fields,
                     "$unset": {"lease_owner": "", "lease_expires": "", "lease_token": "", "gap_code": "",
                                "last_local_review_generation_id": ""}},
                    session=session,
                )
                if result.modified_count != 1:
                    raise ValueError("INPUT_VERSION_CONFLICT")
                now = datetime.now(timezone.utc)
                self.db.events.insert_one(
                    {"_id": f"{task_id}:{generation_id}:identity-confirmed",
                     "task_id": task_id, "generation_id": generation_id,
                     "status": "IDENTITY_CONFIRMED", "company_id": candidate.company_id,
                     "source_id": candidate.source_id, "occurred_at": now}, session=session)
                self.db.outbox.insert_one(
                    {"_id": f"{task_id}:{generation_id}:created", "task_id": task_id,
                     "generation_id": generation_id, "delivered": False}, session=session)
        return confirmed

    def pending_intents(self, limit: int = 100) -> list[dict]:
        return list(self.db.outbox.find({"delivered": False}).limit(limit))

    def mark_delivered(self, intent_id: str) -> None:
        self.db.outbox.update_one({"_id": intent_id}, {"$set": {
            "delivered": True, "delivered_at": datetime.now(timezone.utc),
        }})

    def requeue_unfinished(self, older_than_seconds: int, limit: int = 100) -> int:
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=older_than_seconds)
        candidates = self.db.outbox.find({
            "delivered": True,
            "$or": [{"delivered_at": {"$lte": cutoff}}, {"delivered_at": {"$exists": False}}],
        }).limit(limit)
        reset = 0
        for intent in candidates:
            run = self.db.runs.find_one({"task_id": intent["task_id"], "generation_id": intent["generation_id"]})
            if run is None:
                continue
            if run["status"] == "CREATED" or (
                run["status"] == "RESEARCHING" and
                run.get("lease_expires", now.replace(tzinfo=None)) <= now.replace(tzinfo=None)
            ):
                changed = self.db.outbox.update_one(
                    {"_id": intent["_id"], "delivered": True, "delivered_at": intent.get("delivered_at", {"$exists": False})},
                    {"$set": {"delivered": False}},
                )
                reset += changed.modified_count
        return reset

    def claim_created(self, task_id: str, generation_id: str, worker_id: str, lease_seconds: int = 30,
                      input_hash: str | None = None, lease_token: str | None = None) -> bool:
        expires = datetime.now(timezone.utc) + timedelta(seconds=lease_seconds)
        match = {"task_id": task_id, "generation_id": generation_id, "status": "CREATED"}
        if input_hash is not None:
            match["input_hash"] = input_hash
        with self.db.client.start_session() as session:
            with session.start_transaction():
                result = self.db.runs.update_one(
                    match,
                    {"$set": {"status": "RESEARCHING", "lease_owner": worker_id, "lease_expires": expires,
                              "lease_token": lease_token or worker_id}},
                    session=session,
                )
                if result.modified_count != 1:
                    return False
                self.db.events.insert_one(
                    {"_id": f"{task_id}:{generation_id}:researching", "task_id": task_id, "generation_id": generation_id,
                     "status": "RESEARCHING", "occurred_at": datetime.now(timezone.utc)},
                    session=session,
                )
        return True

    def finish_need_more_data(self, task_id: str, generation_id: str, worker_id: str,
                              input_hash: str | None = None, lease_token: str | None = None,
                              gap_code: str = "LIVE_SOURCE_UNAVAILABLE", source_checkpoint: dict | None = None,
                              riskcase_gate: dict | None = None, snapshot_ref: dict | None = None) -> bool:
        match = {"task_id": task_id, "generation_id": generation_id, "status": "RESEARCHING",
                 "lease_owner": worker_id, "lease_token": lease_token or worker_id,
                 "lease_expires": {"$gt": datetime.now(timezone.utc)}}
        if input_hash is not None:
            match["input_hash"] = input_hash
        with self.db.client.start_session() as session:
            with session.start_transaction():
                result = self.db.runs.update_one(
                    match,
                    {"$set": {"status": "NEED_MORE_DATA", "gap_code": gap_code},
                     "$unset": {"lease_owner": "", "lease_expires": "", "lease_token": ""}},
                    session=session,
                )
                if result.modified_count != 1:
                    return False
                self.db.events.insert_one(
                    {"_id": f"{task_id}:{generation_id}:need-more-data", "task_id": task_id, "generation_id": generation_id,
                     "status": "NEED_MORE_DATA", "gap_code": gap_code,
                     "occurred_at": datetime.now(timezone.utc)},
                    session=session,
                )
                if source_checkpoint is not None:
                    self.db.source_checkpoints.insert_one(
                        {"_id": f"{task_id}:{generation_id}:source", "task_id": task_id,
                         "generation_id": generation_id, "input_hash": input_hash,
                         "source": source_checkpoint, "quantity": source_checkpoint["quantity"],
                         "demo_only": source_checkpoint["demo_only"],
                         **({"snapshot_ref": snapshot_ref} if snapshot_ref is not None else {}),
                         "occurred_at": datetime.now(timezone.utc)},
                        session=session,
                    )
                if riskcase_gate is not None:
                    self.db.riskcase_gates.insert_one(
                        {"_id": f"{task_id}:{generation_id}:riskcase-gate", **riskcase_gate},
                        session=session,
                    )
        return True

    def finish_system_error(self, task_id: str, generation_id: str, worker_id: str,
                            input_hash: str | None = None, lease_token: str | None = None,
                            gap_code: str = "SOURCE_STAGE_ERROR") -> bool:
        match = {"task_id": task_id, "generation_id": generation_id, "status": "RESEARCHING",
                 "lease_owner": worker_id, "lease_token": lease_token or worker_id,
                 "lease_expires": {"$gt": datetime.now(timezone.utc)}}
        if input_hash is not None:
            match["input_hash"] = input_hash
        with self.db.client.start_session() as session:
            with session.start_transaction():
                result = self.db.runs.update_one(
                    match,
                    {"$set": {"status": "SYSTEM_ERROR", "gap_code": gap_code},
                     "$unset": {"lease_owner": "", "lease_expires": "", "lease_token": ""}},
                    session=session,
                )
                if result.modified_count != 1:
                    return False
                self.db.events.insert_one(
                    {"_id": f"{task_id}:{generation_id}:system-error", "task_id": task_id,
                     "generation_id": generation_id, "status": "SYSTEM_ERROR",
                     "gap_code": gap_code, "occurred_at": datetime.now(timezone.utc)},
                    session=session,
                )
        return True

    def reclaim_expired(self, task_id: str, generation_id: str, worker_id: str, lease_seconds: int = 30,
                        input_hash: str | None = None, lease_token: str | None = None) -> bool:
        now = datetime.now(timezone.utc)
        match = {"task_id": task_id, "generation_id": generation_id, "status": "RESEARCHING",
                 "lease_expires": {"$lte": now}}
        if input_hash is not None:
            match["input_hash"] = input_hash
        with self.db.client.start_session() as session:
            with session.start_transaction():
                result = self.db.runs.update_one(
                    match,
                    {"$set": {"lease_owner": worker_id, "lease_expires": now + timedelta(seconds=lease_seconds),
                              "lease_token": lease_token or worker_id}},
                    session=session,
                )
                if result.modified_count != 1:
                    return False
                self.db.events.insert_one(
                    {"_id": f"{task_id}:{generation_id}:reclaim:{uuid4().hex}", "task_id": task_id,
                     "generation_id": generation_id, "status": "LEASE_RECLAIMED", "worker_id": worker_id,
                     "occurred_at": datetime.now(timezone.utc)},
                    session=session,
                )
        return True

    def renew_lease(self, task_id: str, generation_id: str, worker_id: str, lease_token: str,
                    input_hash: str, lease_seconds: int = 30) -> bool:
        now = datetime.now(timezone.utc)
        result = self.db.runs.update_one(
            {"task_id": task_id, "generation_id": generation_id, "input_hash": input_hash,
             "status": "RESEARCHING", "lease_owner": worker_id, "lease_token": lease_token,
             "lease_expires": {"$gt": now}},
            {"$set": {"lease_expires": now + timedelta(seconds=lease_seconds)}},
        )
        return result.modified_count == 1

    def submit_stage_bundle(self, task_id: str, generation_id: str, worker_id: str, lease_token: str,
                            input_hash: str, expected_status: str, next_status: str, *,
                            stage_key: str | None = None, collection: str | None = None, doc: dict | None = None,
                            terminal: bool = False, report_status: str | None = None) -> bool:
        """Advance one pipeline stage, persisting its bundle in the same transaction.

        The update matches the expected status, the current lease token and the
        input hash, so a stale worker, an expired lease or a superseded
        generation can never write. Duplicate delivery hits the unique
        ``(task_id, generation_id)`` index and returns False.
        """
        match = {"task_id": task_id, "generation_id": generation_id, "status": expected_status,
                 "lease_owner": worker_id, "lease_token": lease_token,
                 "lease_expires": {"$gt": datetime.now(timezone.utc)}, "input_hash": input_hash}
        update: dict = {"$set": {"status": next_status}}
        if report_status is not None:
            update["$set"]["report_status"] = report_status
        if terminal:
            update["$unset"] = {"lease_owner": "", "lease_expires": "", "lease_token": ""}
        with self.db.client.start_session() as session:
            with session.start_transaction():
                result = self.db.runs.update_one(match, update, session=session)
                if result.modified_count != 1:
                    return False
                self.db.events.insert_one(
                    {"_id": f"{task_id}:{generation_id}:{next_status}", "task_id": task_id,
                     "generation_id": generation_id, "status": next_status,
                     **({"stage_key": stage_key} if stage_key else {}),
                     "occurred_at": datetime.now(timezone.utc)},
                    session=session,
                )
                if collection is not None and doc is not None:
                    self.db[collection].insert_one(
                        {"_id": f"{task_id}:{generation_id}:{stage_key}", "task_id": task_id,
                         "generation_id": generation_id, "input_hash": input_hash, **doc,
                         "occurred_at": datetime.now(timezone.utc)},
                        session=session,
                    )
        return True

    def record_stage_gap(self, task_id: str, generation_id: str, worker_id: str, lease_token: str,
                         input_hash: str, expected_status: str, gap_code: str, *,
                         terminal_status: str = "NEED_MORE_DATA", report_status: str | None = None,
                         stage_key: str | None = None, collection: str | None = None,
                         gap_doc: dict | None = None) -> bool:
        """Stop the pipeline with an explainable gap, optionally keeping the stage result.

        ``gap_doc`` is used for legitimate non-success results (e.g. a
        SOURCE_PERMISSION_UNKNOWN case bundle). Contract violations pass a
        violation report instead and must never persist the invalid bundle.
        """
        match = {"task_id": task_id, "generation_id": generation_id, "status": expected_status,
                 "lease_owner": worker_id, "lease_token": lease_token,
                 "lease_expires": {"$gt": datetime.now(timezone.utc)}, "input_hash": input_hash}
        with self.db.client.start_session() as session:
            with session.start_transaction():
                result = self.db.runs.update_one(
                    match,
                    {"$set": {"status": terminal_status, "gap_code": gap_code,
                              **({"report_status": report_status} if report_status else {})},
                     "$unset": {"lease_owner": "", "lease_expires": "", "lease_token": ""}},
                    session=session,
                )
                if result.modified_count != 1:
                    return False
                self.db.events.insert_one(
                    {"_id": f"{task_id}:{generation_id}:{terminal_status}:{gap_code}",
                     "task_id": task_id, "generation_id": generation_id,
                     "status": terminal_status, "gap_code": gap_code,
                     "occurred_at": datetime.now(timezone.utc)},
                    session=session,
                )
                if collection is not None and gap_doc is not None and stage_key is not None:
                    self.db[collection].insert_one(
                        {"_id": f"{task_id}:{generation_id}:{stage_key}", "task_id": task_id,
                         "generation_id": generation_id, "input_hash": input_hash, **gap_doc,
                         "recorded_as_gap": gap_code, "occurred_at": datetime.now(timezone.utc)},
                        session=session,
                    )
        return True

    def stage_bundle(self, collection: str, task_id: str, generation_id: str) -> dict | None:
        record = self.db[collection].find_one({"task_id": task_id, "generation_id": generation_id})
        if record is None:
            return None
        return {key: value for key, value in record.items() if key != "_id"}

    def record_accounting_result(self, task_id: str, generation_id: str, input_hash: str, status: str, *,
                                 relation_ids: list[str] | None = None, accounting_bundle_id: str | None = None,
                                 batch_id: str | None = None, gaps: list | None = None,
                                 warnings: list | None = None, demo_only: bool = False,
                                 response: dict | None = None) -> dict | None:
        """Persist one accounting submission atomically; idempotent per generation.

        The unique ``(task_id, generation_id)`` index makes repeat calls no-ops
        (the accounting server itself neither replays nor deduplicates), and
        the run update is guarded by the current generation and input hash so a
        superseded generation can never write. The report terminal state is
        never modified here.
        """
        record = {"kind": "AccountingImportResult", "task_id": task_id, "generation_id": generation_id,
                  "input_hash": input_hash, "accounting_status": status,
                  "relation_ids": relation_ids or [], "gaps": gaps or [], "warnings": warnings or [],
                  "demo_only": demo_only, "occurred_at": datetime.now(timezone.utc)}
        if accounting_bundle_id is not None:
            record["accounting_bundle_id"] = accounting_bundle_id
        if batch_id is not None:
            record["batch_id"] = batch_id
        if response is not None:
            record["response_summary"] = response
        try:
            with self.db.client.start_session() as session:
                with session.start_transaction():
                    self.db.accounting_bundles.insert_one(
                        {"_id": f"{task_id}:{generation_id}:accounting", **record}, session=session)
                    result = self.db.runs.update_one(
                        {"task_id": task_id, "generation_id": generation_id, "input_hash": input_hash,
                         "status": "REPORT_READY"},
                        {"$set": {"accounting_status": status}}, session=session)
                    if result.modified_count != 1:
                        raise DuplicateKeyError("run not in REPORT_READY for this generation")
                    self.db.events.insert_one(
                        {"_id": f"{task_id}:{generation_id}:ACCOUNTING_{status}", "task_id": task_id,
                         "generation_id": generation_id, "status": f"ACCOUNTING_{status}",
                         "occurred_at": datetime.now(timezone.utc)}, session=session)
        except DuplicateKeyError:
            return None
        return {key: value for key, value in record.items() if key != "_id"}

    def accounting_result(self, task_id: str, generation_id: str) -> dict | None:
        record = self.db.accounting_bundles.find_one({"task_id": task_id, "generation_id": generation_id})
        if record is None:
            return None
        return {key: value for key, value in record.items() if key != "_id"}

    def ingest_external_bundles(self, task_id: str, generation_id: str, input_hash: str,
                                case_doc: dict, derivatives_doc: dict) -> bool:
        """Persist externally delivered bundles (four-agent assembly) atomically.

        Idempotent per generation via the collections' unique indexes; the run
        update is guarded by generation + input hash. Does not change the run
        status - assembly happens outside the internal stage pipeline.
        """
        try:
            with self.db.client.start_session() as session:
                with session.start_transaction():
                    # run 身份字段后置覆盖：持久化归属以当前代次为准（pipeline 已门禁一致）。
                    self.db.case_analysis_bundles.insert_one(
                        {"_id": f"{task_id}:{generation_id}:riskcase",
                         **case_doc, "task_id": task_id, "generation_id": generation_id,
                         "input_hash": input_hash,
                         "occurred_at": datetime.now(timezone.utc),
                         "delivered_via": "assembly"}, session=session)
                    self.db.derivatives_bundles.insert_one(
                        {"_id": f"{task_id}:{generation_id}:derivative",
                         **derivatives_doc, "task_id": task_id, "generation_id": generation_id,
                         "input_hash": input_hash,
                         "occurred_at": datetime.now(timezone.utc),
                         "delivered_via": "assembly"}, session=session)
                    result = self.db.runs.update_one(
                        {"task_id": task_id, "generation_id": generation_id, "input_hash": input_hash},
                        {"$set": {"accounting_status": "NOT_SUBMITTED"}}, session=session)
                    if result.matched_count != 1:
                        raise DuplicateKeyError("run generation changed")
                    self.db.events.insert_one(
                        {"_id": f"{task_id}:{generation_id}:ASSEMBLY_INGESTED",
                         "task_id": task_id, "generation_id": generation_id,
                         "status": "ASSEMBLY_INGESTED",
                         "occurred_at": datetime.now(timezone.utc)}, session=session)
        except DuplicateKeyError:
            return False
        return True

    def record_assembly_dispatch(self, task_id: str, generation_id: str, input_hash: str,
                                 status_code: int, response: dict) -> bool:
        result = self.db.runs.update_one(
            {"task_id": task_id, "generation_id": generation_id, "input_hash": input_hash},
            {"$set": {"assembly_dispatch": {"http_status": status_code, "response": response,
                                            "at": datetime.now(timezone.utc).isoformat()}}})
        if result.modified_count != 1:
            return False
        self.db.events.insert_one({"_id": f"{task_id}:{generation_id}:ASSEMBLY_DISPATCHED:{uuid4().hex}",
                                   "task_id": task_id, "generation_id": generation_id,
                                   "status": "ASSEMBLY_DISPATCHED", "http_status": status_code,
                                   "occurred_at": datetime.now(timezone.utc)})
        return True

    def record_accounting_action(self, task_id: str, generation_id: str, action: str,
                                 relation_id: str | None, actor: str) -> bool:
        """Audit trail for a human accounting action forwarded by the base."""
        result = self.db.runs.update_one(
            {"task_id": task_id, "generation_id": generation_id, "status": "REPORT_READY",
             "accounting_status": "IMPORTED"},
            {"$set": {"accounting_last_action": {"action": action, "relation_id": relation_id,
                                                 "actor": actor,
                                                 "at": datetime.now(timezone.utc).isoformat()}}})
        if result.modified_count != 1:
            return False
        self.db.events.insert_one({"_id": f"{task_id}:{generation_id}:ACCOUNTING_ACTION:{action}:{uuid4().hex}",
                                   "task_id": task_id, "generation_id": generation_id,
                                   "status": "ACCOUNTING_ACTION", "action": action,
                                   "actor": actor, "relation_id": relation_id,
                                   "occurred_at": datetime.now(timezone.utc)})
        return True

    def pipeline_summary(self, task_id: str, generation_id: str) -> dict:
        """Minimal per-stage presence summary for API/page display."""
        stages: dict = {}
        for key, collection in (("riskcase", "case_analysis_bundles"),
                                ("derivative", "derivatives_bundles"),
                                ("derivreport", "deriv_report_results"),
                                ("accounting", "accounting_bundles")):
            record = self.db[collection].find_one(
                {"task_id": task_id, "generation_id": generation_id},
                {"bundle_id": 1, "kind": 1, "outcome": 1, "report_status": 1,
                 "recorded_as_gap": 1, "case_bundle_id": 1, "report_type": 1,
                 "accounting_status": 1, "relation_ids": 1},
            )
            if record:
                record.pop("_id", None)
                stages[key] = record
        return stages

    @staticmethod
    def _snapshot(record: dict) -> RunSnapshot:
        return RunSnapshot(**{name: record.get(name) for name in RunSnapshot.__dataclass_fields__
                              if name in record})

    @classmethod
    def _same_request(cls, record: dict, company_name: str, run_mode: str = "live") -> RunSnapshot:
        if record.get("requested_company_name", record["company_name"]) != company_name.strip() or record.get("run_mode", "live") != run_mode:
            raise IdempotencyConflict("idempotency key was used for a different company")
        return cls._snapshot(record)
