# D2 RiskCase Review Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the current user commodity path into a traceable RiskCase candidate with one version-bound local review record, while keeping reports and derivatives closed.

**Architecture:** A pure builder creates a four-link candidate from current-generation user input and the confirmed entity, with subject, period, provenance, premises, unknowns, and a restricted claim scope on every link. A review record can accept the path as a user-provided conditional path or return it for correction; it is append-only, tied to generation and input hash, and never marks user assertions as public facts. The API and UI expose the candidate and local review state. No role system is introduced; local review is expressly unauthenticated and cannot publish a report.

**Tech Stack:** Python/FastAPI/PyMongo/MongoDB transactions, Vue 3/Vitest.

**Spec:** `docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md`, sections 4.1–4.3 and 5.

## Global Constraints

- Only this project directory may be modified. Never bulk-delete files or directories.
- Keep company name as the sole mandatory input for initial task creation.
- User material remains `USER_PROVIDED_UNCORROBORATED`; conditional links never become verified facts.
- Do not design products, price, backtest, generate reports, or assert authenticated business approval.

## Review Focus

- A mismatch of task, generation, input hash, entity or link count must block candidate construction.
- For this user-input route, the first link must identify a specific commodity and role and retain its server-issued user reference; direct-source intake remains closed pending source rights.
- A fourth-link conditional statement cannot be promoted to observed financial impact.
- A review on an old generation must not appear as current after input correction or resubmission.
- A local review record must not release the report or change provenance labels.

---

### Task 1: Pure candidate and review contract

**Files:** `backend/app/riskcase_candidate.py`, `backend/tests/test_riskcase_candidate.py`.

- [x] Write tests for complete, missing, mismatched and conditional user path inputs; observe failure.
- [x] Implement candidate with per-link subject, period, provenance, claim scope and gap list.
- [x] Run targeted tests.

### Task 2: Version-bound review persistence and API

**Files:** `backend/app/mongo_repository.py`, `backend/app/main.py`, `backend/tests/test_mongo_repository.py`, `backend/tests/test_run_api.py`.

- [x] Write integration tests for current review, stale generation, returned path, report still closed; observe failure.
- [x] Add append-only local review record and current-generation candidate/review endpoints.
- [x] Run targeted and full backend tests.

### Task 3: UI and documentation

**Files:** `frontend/src/api/runs.ts`, `frontend/src/App.vue`, `frontend/tests/run-flow.test.ts`, `docs/d0/progress.md`, `README.md`.

- [x] Write UI test for candidate, local review disclosure and no report release; observe failure.
- [x] Implement the view and review input, without an approval claim.
- [x] Run frontend tests/build, backend suite, diff check and update progress.

## Execution record

2026-11-02：完整后端 104 项、Vue 组件 15 项、前端 API 6 项通过；生产构建及 `git diff --check` 通过。官方平台入口复核没有找到项目专属的自动获取、留存、模型传输或报告导出授权，真实来源适配器保持关闭。本机复核记录明确标为身份未认证，不放行报告。
