# D1 System Foundation Implementation Plan

> 历史实施草案。2026-10-30 的环境障碍与文件布局仅记录当时计划；当前验收结果和实际实现见 [D1 收口计划](2026-10-31-d1-closure.md)及[阶段状态](../../d0/progress.md)。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a local, separately running Vue frontend, FastAPI API, MongoDB-backed task state, Redis Streams delivery, and one worker with recoverable task transitions.

**Architecture:** MongoDB is the durable record and holds a transactional outbox; Redis Stream wakes the worker. The API and worker compare generation, input hash and lease before state changes. Synthetic fixtures exercise the workflow while external source rights remain unresolved.

**Tech Stack:** Vue 3, TypeScript, Vite; FastAPI and Python; MongoDB replica set; Redis Streams; pytest and frontend component tests.

**Spec:** [总体建设方案 v1.3](../specs/2026-10-29-enterprise-risk-management-system-design.md), especially sections 3, 5 and D1 in section 8; [D0 契约](../../d0/contracts.md).

## Global Constraints

- All project files, runtime data and Git actions stay inside this repository; parent references are read-only. Never bulk-delete files or directories.
- MongoDB must support multi-collection transactions in development and acceptance. Redis is never the only copy of task, evidence, model or report state.
- Expose `/api/v1`; a run initially requires only company name. Bind locally in the first phase. Do not store credentials in Git.
- Every stage result carries task, company, generation, input version/hash and reference IDs. Old generations cannot publish.
- External data permissions are open. Use clearly marked synthetic fixtures for D1 tests; do not treat old MVP seed values as verified enterprise facts.

## Review Focus

1. Duplicate `POST /runs` with the same idempotency key returns the same task and one outbox intent.
2. Relay crash after Redis write but before marking delivery can resend without duplicate execution or report publication.
3. Worker crash after MongoDB commit but before stream acknowledgment can replay without duplicate stage output.
4. Input update while an old worker holds a lease prevents old generation state and report publication.
5. Redis or MongoDB outage exposes a recoverable status; it cannot silently lose or falsely finish a task.

---

### Task 1: Reproducible local services and health

**Files:** Create `backend/pyproject.toml`, `backend/app/main.py`, `backend/app/settings.py`, `frontend/package.json`, `frontend/src/main.ts`, `frontend/src/App.vue`, `infra/README.md`, `tests/test_health.py`.

**Interfaces:** `GET /api/v1/health/live` checks the process; `GET /api/v1/health/ready` checks MongoDB and Redis separately, returning unavailable when either is missing. Configuration uses project-local environment variables and a non-committed local file; the sample contains placeholders only.

- [ ] Write `tests/test_health.py`: liveness responds without services; readiness reports the failed dependency and never reports ready if MongoDB lacks transaction support.
- [ ] Run `python -m pytest tests/test_health.py -q` and observe failure.
- [ ] Add minimal backend and frontend bootstraps, project-local run instructions, and service health checks. Document a MongoDB single-node replica set and Redis Stream setup; do not substitute standalone MongoDB or SQLite.
- [ ] Run the health test, frontend build, and a manual local launch check; record exact tool versions and results in `infra/README.md`.

### Task 2: MongoDB task, outbox and generation store

**Files:** Create `backend/app/runs/models.py`, `backend/app/runs/repository.py`, `backend/app/runs/service.py`, `backend/app/db.py`, `tests/test_run_repository.py`.

**Interfaces:** `RunService.create(company_name, idempotency_key) -> Run`; `RunService.update_input(run_id, expected_version, payload) -> Run`; repository methods atomically save run, event and outbox intent. Unique keys cover idempotency and stage result identity; each change creates a new generation and input hash.

- [ ] Write integration tests for duplicate creation, optimistic version conflict, new generation, and transaction rollback leaving neither partial run nor orphan outbox intent.
- [ ] Run `python -m pytest tests/test_run_repository.py -q` and observe failure.
- [ ] Implement collections, indexes, repository, service and MongoDB transaction boundaries.
- [ ] Run the integration tests against a disposable project-local MongoDB replica set and confirm pass.

### Task 3: Redis delivery, lease and recovery

**Files:** Create `backend/app/queue/relay.py`, `backend/app/queue/worker.py`, `backend/app/runs/lease.py`, `backend/app/runs/checkpoint.py`, `backend/app/sources/adapter.py`, `backend/app/sources/fixture.py`, `tests/test_delivery_recovery.py`, `tests/test_source_adapter.py`.

**Interfaces:** Relay scans pending MongoDB outbox intents and sends `{run_id, generation_id}` to Redis Stream. Worker claims a lease, renews it, commits stage state with compare-and-set on generation/hash/lease, then acknowledges. Recovery scans pending intents and unacknowledged messages. Source adapter returns typed provenance and permission status; the fixture adapter is explicitly synthetic, and unavailable live sources return a gap/error rather than invented content.

- [ ] Write integration tests for duplicate stream messages, relay post-send crash, worker post-commit crash, lease expiry/reclaim, MongoDB outage and Redis outage, including report publication count of at most one. Add source adapter tests for synthetic provenance and fail-closed live-source absence.
- [ ] Run `python -m pytest tests/test_delivery_recovery.py -q` and observe failure.
- [ ] Implement relay, worker, checkpoint and source adapter rules using the current D0 contract; use a deterministic synthetic stage function initially.
- [ ] Run recovery tests with real MongoDB and Redis; inspect task, event and outbox records after each injected failure.

### Task 4: Task and report API contract

**Files:** Create `backend/app/runs/routes.py`, `backend/app/reports/routes.py`, `backend/app/api/errors.py`, `tests/test_run_api.py`.

**Interfaces:** `POST /api/v1/runs` accepts company name and idempotency key; `GET /api/v1/runs/{id}` and `/events` expose current generation and status. `POST /inputs` requires expected object version. `GET /report` returns current verified report only, otherwise `409 REPORT_NOT_READY` with next action. D1 can return an explicit not-ready report state; no report renderer is implied.

- [ ] Write API tests for create/read, missing run, conflict, old generation, no report, and safe error payloads.
- [ ] Run `python -m pytest tests/test_run_api.py -q` and observe failure.
- [ ] Implement routes against Task 2 services, including local-only binding guidance.
- [ ] Run API tests and verify response schema and status codes.

### Task 5: Independent frontend task flow

**Files:** Create `frontend/src/api/runs.ts`, `frontend/src/views/RunCreate.vue`, `frontend/src/views/RunProgress.vue`, `frontend/src/views/ReportGate.vue`, `frontend/src/components/SourceBadge.vue`, `frontend/src/router.ts`, `frontend/tests/run-flow.test.ts`.

**Interfaces:** Frontend calls the versioned API and displays company-name entry, task ID, real task state, missing-data/identity prompts, retryable service error and report-not-ready reason. Synthetic task results carry an explicit demo badge; the UI never shows a fabricated report as verified.

- [ ] Write component tests for run submission, status update, `IDENTITY_AMBIGUOUS`, `NEED_MORE_DATA`, dependency outage and `409 REPORT_NOT_READY`.
- [ ] Run the frontend test command defined in `frontend/package.json` and observe failure.
- [ ] Implement views and typed API client; polling or short progress wakeups may be used, but MongoDB API state remains authoritative.
- [ ] Run component tests and `npm run build`; manually verify the flow against local API.

### Task 6: D1 acceptance and documentation

**Files:** Update `README.md`, `docs/d0/progress.md`, `infra/README.md`; create `tests/test_d1_e2e.py`.

**Interfaces:** One command set starts independent frontend, API, relay, worker, MongoDB and Redis services locally; D1 acceptance records versions, commands and outcomes.

- [ ] Write end-to-end checks covering run creation, real progress, synthetic stage completion, restart/reclaim, duplicate delivery and old generation rejection.
- [ ] Run the full backend/frontend test commands and a real-service smoke test; verify MongoDB replica-set transaction behavior, not just an in-memory mock.
- [ ] Update progress only after inspecting the actual results. D1 remains incomplete if MongoDB/Redis services, crash recovery or generation protection cannot be verified.

## Execution gate

This plan is preparatory while D0 contracts and gold samples await review. On 2026-10-30, `mongod` and Docker were not found in the current PATH, so real MongoDB transaction and D1 end-to-end tests cannot yet pass in this environment. Service setup must stay within the authorized project directory or use an already available external service without writing outside the project; do not silently fall back to SQLite.
