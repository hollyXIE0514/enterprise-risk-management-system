"""Versioned local API for research runs."""

from dataclasses import asdict
import os
from uuid import uuid4
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictStr
from pymongo import MongoClient
from redis import Redis

from .mongo_repository import IdempotencyConflict, MongoRunRepository
from .accounting import client_from_env, submit_accounting
from .assembly import AssemblyError, AssemblyPipeline, derivreport_client_from_env
from .source_leads import source_leads_for_run


class CreateRunBody(BaseModel):
    company_name: str
    run_mode: Literal["live", "demo"] = "live"


class CompanyCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company_name: StrictStr


class UpdateInputBody(BaseModel):
    expected_version: int
    payload: CompanyCorrection


class CompanyConfirmationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int
    company_id: StrictStr


class RetryRunBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int


class UserRiskEvidenceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int
    payload: dict


class LocalRiskReviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int
    generation_id: StrictStr
    decision: Literal["ACCEPT_AS_USER_PROVIDED", "RETURN_FOR_CORRECTION"]
    reviewer_reference: StrictStr
    rationale: StrictStr


class AccountingActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "test", "entries", "entries_review", "close"]
    actor: StrictStr
    decision: StrictStr | None = None
    comment: StrictStr | None = None


class AssemblySubmitBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_bundle_path: StrictStr
    derivative_bundle_path: StrictStr


def create_app(repository: MongoRunRepository | None = None, redis_client: Redis | None = None,
               accounting_client=None, derivreport_client=None) -> FastAPI:
    app = FastAPI(title="Enterprise Risk Research", version="0.1.0")
    active_repository = repository
    active_redis = redis_client
    active_accounting = accounting_client
    active_derivreport = derivreport_client

    def accounting() -> object | None:
        nonlocal active_accounting
        if active_accounting is None:
            active_accounting = client_from_env()
        return active_accounting

    def derivreport() -> object | None:
        nonlocal active_derivreport
        if active_derivreport is None:
            active_derivreport = derivreport_client_from_env()
        return active_derivreport

    def repo() -> MongoRunRepository:
        nonlocal active_repository
        if active_repository is None:
            uri = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev")
            database = os.environ.get("MONGO_DATABASE", "risk_dev")
            active_repository = MongoRunRepository(MongoClient(uri)[database])
            active_repository.ensure_indexes()
        return active_repository

    @app.get("/api/v1/health/live")
    def live() -> dict:
        return {"status": "ok"}

    @app.get("/api/v1/health/ready")
    def ready():
        nonlocal active_redis
        mongo_status = "ready"
        redis_status = "ready"
        try:
            hello = repo().db.client.admin.command("hello")
            if not hello.get("setName"):
                mongo_status = "unavailable"
        except Exception:
            mongo_status = "unavailable"
        try:
            if active_redis is None:
                active_redis = Redis.from_url(os.environ.get("REDIS_URL", "redis://127.0.0.1:6381/0"),
                                              socket_connect_timeout=1)
            active_redis.ping()
        except Exception:
            redis_status = "unavailable"
        if mongo_status != "ready" or redis_status != "ready":
            return JSONResponse(status_code=503, content={
                "status": "unavailable", "mongo": mongo_status, "redis": redis_status,
            })
        return {"status": "ready", "mongo": mongo_status, "redis": redis_status}

    @app.post("/api/v1/runs", status_code=201)
    def create_run(body: CreateRunBody, idempotency_key: str = Header(alias="Idempotency-Key")) -> dict:
        try:
            run = repo().create(body.company_name, idempotency_key, f"run-{uuid4().hex}", f"gen-{uuid4().hex}",
                                run_mode=body.run_mode)
        except IdempotencyConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return asdict(run)

    @app.get("/api/v1/runs/{task_id}")
    def get_run(task_id: str) -> dict:
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        return asdict(run)

    @app.post("/api/v1/runs/{task_id}/inputs")
    def update_inputs(task_id: str, body: UpdateInputBody) -> dict:
        try:
            updated = repo().update_input(task_id, body.expected_version, body.payload.model_dump(), f"gen-{uuid4().hex}")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND") from exc
        except ValueError as exc:
            code = str(exc)
            raise HTTPException(status_code=409 if code == "INPUT_VERSION_CONFLICT" else 422, detail=code) from exc
        return asdict(updated)

    @app.get("/api/v1/runs/{task_id}/company-candidates")
    def get_company_candidates(task_id: str) -> dict:
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        return {"task_id": task_id, "generation_id": run.generation_id,
                "candidates": [asdict(candidate) for candidate in repo().candidates_for_run(run)]}

    @app.get("/api/v1/runs/{task_id}/sources")
    def get_sources(task_id: str) -> dict:
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        catalog = source_leads_for_run(run)
        latest = repo().get(task_id)
        if (latest is None or latest.generation_id != run.generation_id or
                latest.input_hash != run.input_hash or latest.input_version != run.input_version):
            raise HTTPException(status_code=409, detail="SOURCE_LEADS_GENERATION_CHANGED")
        return catalog

    @app.get("/api/v1/runs/{task_id}/audit")
    def get_current_audit(task_id: str) -> dict:
        try:
            return repo().current_audit(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND") from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/v1/runs/{task_id}/risk-evidence")
    def submit_risk_evidence(task_id: str, body: UserRiskEvidenceBody) -> dict:
        try:
            updated = repo().submit_user_risk_evidence(task_id, body.expected_version, body.payload,
                                                       f"gen-{uuid4().hex}")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND") from exc
        except ValueError as exc:
            code = str(exc)
            raise HTTPException(status_code=409 if code == "INPUT_VERSION_CONFLICT" else 422, detail=code) from exc
        return asdict(updated)

    @app.get("/api/v1/runs/{task_id}/risk-evidence")
    def get_risk_evidence(task_id: str):
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        record = repo().user_risk_evidence(task_id, run.generation_id)
        if record is None:
            return JSONResponse(status_code=409, content={
                "code": "USER_RISK_EVIDENCE_NOT_READY", "generation_id": run.generation_id})
        return record

    @app.get("/api/v1/runs/{task_id}/riskcase-candidate")
    def get_riskcase_candidate(task_id: str):
        if repo().get(task_id) is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        try:
            candidate = repo().riskcase_candidate(task_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if candidate is None:
            return JSONResponse(status_code=409, content={"code": "RISKCASE_CANDIDATE_NOT_READY"})
        return candidate

    @app.post("/api/v1/runs/{task_id}/riskcase-review")
    def record_riskcase_review(task_id: str, body: LocalRiskReviewBody) -> dict:
        try:
            return repo().record_local_risk_review(task_id, body.expected_version, body.generation_id,
                                                   body.decision, body.reviewer_reference, body.rationale)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND") from exc
        except ValueError as exc:
            code = str(exc)
            conflict = {"INPUT_VERSION_CONFLICT", "REVIEW_GENERATION_CONFLICT", "REVIEW_ALREADY_RECORDED",
                        "RISKCASE_GATE_NOT_READY", "USER_RISK_EVIDENCE_NOT_READY", "RISKCASE_INPUT_MISMATCH"}
            raise HTTPException(status_code=409 if code in conflict else 422, detail=code) from exc

    @app.post("/api/v1/runs/{task_id}/company-confirmation")
    def confirm_company(task_id: str, body: CompanyConfirmationBody) -> dict:
        try:
            confirmed = repo().confirm_company(task_id, body.expected_version,
                                               body.company_id, f"gen-{uuid4().hex}")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND") from exc
        except ValueError as exc:
            code = str(exc)
            raise HTTPException(status_code=409 if code in {"INPUT_VERSION_CONFLICT", "IDENTITY_NOT_AMBIGUOUS"} else 422,
                                detail=code) from exc
        return asdict(confirmed)

    @app.post("/api/v1/runs/{task_id}/retry")
    def retry_run(task_id: str, body: RetryRunBody) -> dict:
        try:
            retried = repo().retry_run(task_id, body.expected_version, f"gen-{uuid4().hex}")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND") from exc
        except ValueError as exc:
            code = str(exc)
            raise HTTPException(status_code=409 if code in {"INPUT_VERSION_CONFLICT", "RUN_NOT_RETRYABLE"} else 422,
                                detail=code) from exc
        return asdict(retried)

    @app.get("/api/v1/runs/{task_id}/events")
    def get_events(task_id: str) -> dict:
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        return {"task_id": task_id, "generation_id": run.generation_id,
                "events": repo().events(task_id, run.generation_id)}

    @app.get("/api/v1/runs/{task_id}/source-checkpoint")
    def get_source_checkpoint(task_id: str):
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        checkpoint = repo().source_checkpoint(task_id, run.generation_id)
        if checkpoint is None:
            return JSONResponse(status_code=409, content={
                "code": "SOURCE_CHECKPOINT_NOT_READY", "generation_id": run.generation_id,
            })
        return checkpoint

    @app.get("/api/v1/runs/{task_id}/riskcase-gate")
    def get_riskcase_gate(task_id: str):
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        gate = repo().riskcase_gate(task_id, run.generation_id)
        if gate is None:
            return JSONResponse(status_code=409, content={
                "code": "RISKCASE_GATE_NOT_READY", "generation_id": run.generation_id,
            })
        return gate

    @app.get("/api/v1/runs/{task_id}/report")
    def get_report(task_id: str):
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        if run.status == "REPORT_READY":
            report = repo().stage_bundle("deriv_report_results", task_id, run.generation_id)
            latest = repo().get(task_id)
            if (report is not None and latest is not None
                    and latest.generation_id == run.generation_id and latest.input_hash == run.input_hash
                    and latest.status == "REPORT_READY"
                    and report.get("report_status") == "REPORT_READY"):
                return report
            # Status claims READY but the current-generation body is gone or
            # the generation changed mid-read: never serve a stale report.
            raise HTTPException(status_code=409, detail="REPORT_STATE_MISMATCH")
        next_action = {
            "NEED_MORE_DATA": "PROVIDE_AUTHORIZED_SOURCE",
            "IDENTITY_AMBIGUOUS": "CONFIRM_LEGAL_ENTITY",
            "SYSTEM_ERROR": "RETRY_LATER",
            "VALIDATION_FAILED": "CORRECT_INPUT_AND_RETRY",
        }.get(run.status, "WAIT_FOR_RESEARCH")
        if run.gap_code == "RISKCASE_REVIEW_PENDING":
            next_action = "WAIT_FOR_BUSINESS_REVIEW"
        return JSONResponse(status_code=409, content={
            "code": "REPORT_NOT_READY", "status": run.status,
            "gap_code": run.gap_code, "next_action": next_action,
        })

    @app.get("/api/v1/runs/{task_id}/bundles")
    def get_bundles(task_id: str):
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        stages = repo().pipeline_summary(task_id, run.generation_id)
        latest = repo().get(task_id)
        if latest is None or latest.generation_id != run.generation_id or latest.input_hash != run.input_hash:
            raise HTTPException(status_code=409, detail="BUNDLES_GENERATION_CHANGED")
        if not stages:
            return JSONResponse(status_code=409, content={
                "code": "BUNDLES_NOT_READY", "generation_id": run.generation_id,
                "status": run.status,
            })
        return {"task_id": task_id, "generation_id": run.generation_id,
                "run_status": latest.status, "gap_code": latest.gap_code, "stages": stages}

    @app.get("/api/v1/runs/{task_id}/model-runs")
    def get_model_runs(task_id: str):
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        derivatives = repo().stage_bundle("derivatives_bundles", task_id, run.generation_id)
        latest = repo().get(task_id)
        if latest is None or latest.generation_id != run.generation_id or latest.input_hash != run.input_hash:
            raise HTTPException(status_code=409, detail="MODEL_RUNS_GENERATION_CHANGED")
        if derivatives is None or not derivatives.get("model_runs"):
            # A derivatives bundle without ModelRuns (e.g. QUALITATIVE_ONLY)
            # must never look like a quantified result.
            return JSONResponse(status_code=409, content={
                "code": "MODEL_RUNS_NOT_READY", "generation_id": run.generation_id,
                "data_gaps": derivatives.get("data_gaps", []) if derivatives else [],
            })
        return {"task_id": task_id, "generation_id": run.generation_id,
                "case_bundle_id": derivatives.get("case_bundle_id"),
                "proposals": derivatives.get("proposals", []),
                "model_runs": derivatives.get("model_runs", []),
                "data_gaps": derivatives.get("data_gaps", [])}

    @app.get("/api/v1/runs/{task_id}/demo-report-preview")
    def get_demo_report_preview(task_id: str) -> dict:
        try:
            return repo().demo_report_preview(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND") from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    def _run_for_accounting(task_id: str):
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        latest = repo().get(task_id)
        if latest is None or latest.generation_id != run.generation_id or latest.input_hash != run.input_hash:
            raise HTTPException(status_code=409, detail="ACCOUNTING_GENERATION_CHANGED")
        return run, latest

    @app.get("/api/v1/runs/{task_id}/accounting")
    def get_accounting(task_id: str):
        run, latest = _run_for_accounting(task_id)
        record = repo().accounting_result(task_id, run.generation_id)
        if record is None or run.accounting_status == "NOT_SUBMITTED":
            next_action = ("WAIT_FOR_REPORT" if run.status != "REPORT_READY"
                           else "CONFIGURE_HEDGE_ACCOUNTING_SERVICE")
            return JSONResponse(status_code=409, content={
                "code": "ACCOUNTING_NOT_SUBMITTED", "generation_id": run.generation_id,
                "accounting_status": run.accounting_status, "next_action": next_action,
            })
        return {"task_id": task_id, "generation_id": run.generation_id,
                "run_status": latest.status, "accounting_status": run.accounting_status, **record}

    @app.post("/api/v1/runs/{task_id}/accounting/resubmit")
    def resubmit_accounting(task_id: str):
        run, _ = _run_for_accounting(task_id)
        if run.status != "REPORT_READY" or run.report_status != "REPORT_READY":
            return JSONResponse(status_code=409, content={
                "code": "ACCOUNTING_NOT_READY", "generation_id": run.generation_id,
                "status": run.status, "next_action": "WAIT_FOR_REPORT",
            })
        client = accounting()
        if client is None:
            return JSONResponse(status_code=409, content={
                "code": "ACCOUNTING_NOT_CONFIGURED", "generation_id": run.generation_id,
                "next_action": "SET_HEDGE_ACCOUNTING_BASE_URL",
            })
        case_doc = repo().stage_bundle("case_analysis_bundles", task_id, run.generation_id)
        derivatives_doc = repo().stage_bundle("derivatives_bundles", task_id, run.generation_id)
        report_doc = repo().stage_bundle("deriv_report_results", task_id, run.generation_id)
        produced = {doc["kind"]: doc for doc in (case_doc, derivatives_doc, report_doc) if doc}
        record = submit_accounting(repo(), client, run, produced)
        if record is None:
            return JSONResponse(status_code=409, content={
                "code": "ACCOUNTING_ALREADY_SUBMITTED", "generation_id": run.generation_id,
                "accounting_status": repo().get(task_id).accounting_status,
            })
        return {"task_id": task_id, "generation_id": run.generation_id, **record}

    @app.post("/api/v1/runs/{task_id}/accounting/relations/{relation_id}/actions")
    def accounting_action(task_id: str, relation_id: str, body: AccountingActionBody):
        run, _ = _run_for_accounting(task_id)
        record = repo().accounting_result(task_id, run.generation_id)
        if record is None or run.accounting_status != "IMPORTED":
            return JSONResponse(status_code=409, content={
                "code": "ACCOUNTING_NOT_IMPORTED", "generation_id": run.generation_id,
                "accounting_status": run.accounting_status,
            })
        client = accounting()
        if client is None:
            return JSONResponse(status_code=409, content={
                "code": "ACCOUNTING_NOT_CONFIGURED", "generation_id": run.generation_id,
                "next_action": "SET_HEDGE_ACCOUNTING_BASE_URL",
            })
        payload = {key: value for key, value in (("decision", body.decision), ("comment", body.comment))
                   if value is not None}
        try:
            status, response = client.relation_action(body.action, relation_id, payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if status >= 400:
            return JSONResponse(status_code=status, content={
                "code": "ACCOUNTING_ACTION_REJECTED", "error": response,
            })
        if not repo().record_accounting_action(task_id, run.generation_id, body.action,
                                               relation_id, body.actor):
            raise HTTPException(status_code=409, detail="ACCOUNTING_STATE_CHANGED")
        return {"task_id": task_id, "generation_id": run.generation_id,
                "action": body.action, "actor": body.actor, "result": response}

    @app.get("/api/v1/runs/{task_id}/accounting/export")
    def accounting_export(task_id: str):
        run, _ = _run_for_accounting(task_id)
        record = repo().accounting_result(task_id, run.generation_id)
        if record is None or run.accounting_status != "IMPORTED":
            return JSONResponse(status_code=409, content={
                "code": "ACCOUNTING_NOT_IMPORTED", "generation_id": run.generation_id,
            })
        client = accounting()
        if client is None:
            return JSONResponse(status_code=409, content={
                "code": "ACCOUNTING_NOT_CONFIGURED", "generation_id": run.generation_id,
            })
        status, response = client.export_bundles(record.get("relation_ids") or None)
        if status >= 400:
            return JSONResponse(status_code=status, content={
                "code": "ACCOUNTING_EXPORT_FAILED", "error": response,
            })
        return response

    @app.post("/api/v1/runs/{task_id}/assembly/submit")
    def assembly_submit(task_id: str, body: AssemblySubmitBody):
        run, latest = repo().get(task_id), None
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        latest = repo().get(task_id)
        if latest is None or latest.generation_id != run.generation_id or latest.input_hash != run.input_hash:
            raise HTTPException(status_code=409, detail="ASSEMBLY_GENERATION_CHANGED")
        pipeline = AssemblyPipeline(repo(), derivreport())
        try:
            record = pipeline.submit(latest, body.case_bundle_path, body.derivative_bundle_path)
        except AssemblyError as exc:
            codes_409 = {"DERIVREPORT_NOT_CONFIGURED", "BUNDLE_GENERATION_MISMATCH",
                         "BUNDLE_SCHEMA_VERSION", "CONTRACT_VIOLATIONS", "CASE_NOT_SUCCESS",
                         "ENTITY_NOT_CONFIRMED", "ASSEMBLY_ALREADY_SUBMITTED"}
            payload = {"code": exc.code, "generation_id": latest.generation_id}
            if exc.detail:
                payload["detail"] = exc.detail
            return JSONResponse(status_code=409 if exc.code in codes_409 else 422, content=payload)
        except FileNotFoundError as exc:
            return JSONResponse(status_code=422, content={
                "code": "BUNDLE_FILE_MISSING", "detail": str(exc),
            })
        return {"task_id": task_id, "generation_id": latest.generation_id, **record}

    @app.get("/api/v1/runs/{task_id}/assembly")
    def assembly_status(task_id: str):
        run = repo().get(task_id)
        if run is None:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND")
        record = repo().stage_bundle("case_analysis_bundles", task_id, run.generation_id)
        derivatives = repo().stage_bundle("derivatives_bundles", task_id, run.generation_id)
        if record is None and derivatives is None:
            return JSONResponse(status_code=409, content={
                "code": "ASSEMBLY_NOT_SUBMITTED", "generation_id": run.generation_id,
                "next_action": "POST_BUNDLE_FILE_PATHS",
            })
        return {"task_id": task_id, "generation_id": run.generation_id,
                "run_status": run.status, "accounting_status": run.accounting_status,
                "assembly_dispatch": getattr(run, "assembly_dispatch", None) or
                (repo().db.runs.find_one({"task_id": task_id}, {"assembly_dispatch": 1}) or {}).get("assembly_dispatch"),
                "case_bundle": record, "derivatives_bundle": derivatives}

    return app


app = create_app()
