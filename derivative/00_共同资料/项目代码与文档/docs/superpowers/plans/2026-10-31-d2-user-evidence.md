# D2 User Risk Evidence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user supplement a confirmed legal entity with a versioned, explicitly uncorroborated four-link commodity risk path, and show its structural gaps without releasing a report.

**Architecture:** A strict API accepts only user assertions and conditional inferences. MongoDB stores each submitted record with its generation, source label, and verification state in the same transaction as the new task generation and outbox intent. The worker constructs the gate only from that current generation. The UI displays the record and distinguishes structural completeness from independent verification.

**Tech Stack:** FastAPI, Pydantic, PyMongo transactions, Redis Streams, Vue 3, unittest, Vitest.

**Spec:** `docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md`, sections 4.3 and 5.

## Global Constraints

- Company name remains the only required input to create a task.
- User records cannot establish legal identity or become independently verified public facts.
- No derivative design, pricing, backtest, or report release in this plan.
- Never delete files or directories in bulk; work stays inside this project.

## Review Focus

- Unconfirmed entity must reject user evidence.
- Stale expected version must not write a record or outbox intent.
- Old generation evidence must not be used after a company correction.
- User supplied reference IDs and `DIRECT_SOURCE` claims must be rejected.
- Structurally complete user evidence must remain uncorroborated and report blocked.

---

### Task 1: Evidence contract and gate

**Files:** `backend/app/user_risk_evidence.py`, `backend/app/riskcase_gate.py`, `backend/tests/test_user_risk_evidence.py`, `backend/tests/test_riskcase_gate.py`.

- [x] Write tests for strict four-link user input, current confirmed identity, derived references and uncorroborated gate status.
- [x] Run targeted tests and observe failure.
- [x] Implement normalization, packet construction and gate distinction.
- [x] Run targeted tests and full backend suite.

### Task 2: Versioned persistence and worker

**Files:** `backend/app/run_core.py`, `backend/app/mongo_repository.py`, `backend/app/worker.py`, `backend/tests/test_mongo_repository.py`, `backend/tests/test_worker.py`.

- [x] Write integration tests for transaction, stale version, worker current generation and report block.
- [x] Run tests and observe failure.
- [x] Implement atomic write/read and worker gate input.
- [x] Run integration and full backend suite.

### Task 3: API and user interface

**Files:** `backend/app/main.py`, `frontend/src/api/runs.ts`, `frontend/src/App.vue`, matching tests, `README.md`, `docs/d0/progress.md`.

- [x] Write API and UI tests for user path, disclosure and status.
- [x] Run tests and observe failure.
- [x] Implement endpoints and form.
- [x] Run backend, frontend tests and build; inspect diff.

## Execution record

2026-10-31：三个任务已按测试先行实现。用户资料仅可由已确认主体的真实研究任务提交，服务器生成引用；MongoDB 事务将记录、新代次和投递意图一起写入。worker 只读取当前代次；结构完整也保留 `RISKCASE_REVIEW_PENDING` 与报告 `409`。系统错误重试保留用户记录并换新代次引用。验证记录见 `docs/d0/progress.md`。
