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


def create_app(repository: MongoRunRepository | None = None, redis_client: Redis | None = None) -> FastAPI:
    app = FastAPI(title="Enterprise Risk Research", version="0.1.0")
    active_repository = repository
    active_redis = redis_client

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
        next_action = {
            "NEED_MORE_DATA": "PROVIDE_AUTHORIZED_SOURCE",
            "IDENTITY_AMBIGUOUS": "CONFIRM_LEGAL_ENTITY",
            "SYSTEM_ERROR": "RETRY_LATER",
        }.get(run.status, "WAIT_FOR_RESEARCH")
        if run.gap_code == "RISKCASE_REVIEW_PENDING":
            next_action = "WAIT_FOR_BUSINESS_REVIEW"
        return JSONResponse(status_code=409, content={
            "code": "REPORT_NOT_READY", "status": run.status,
            "gap_code": run.gap_code, "next_action": next_action,
        })

    @app.get("/api/v1/runs/{task_id}/demo-report-preview")
    def get_demo_report_preview(task_id: str) -> dict:
        try:
            return repo().demo_report_preview(task_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="RUN_NOT_FOUND") from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    return app


app = create_app()
