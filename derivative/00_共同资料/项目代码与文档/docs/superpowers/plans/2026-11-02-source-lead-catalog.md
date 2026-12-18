# Source Lead Catalog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show current-task official filing leads and explicit use-rights gaps without admitting the filing content as evidence.

**Architecture:** A versioned in-code pilot catalog contains only previously manually located official filing metadata. A pure selector filters by confirmed legal entity and live mode and emits the current task generation. A read-only API and Vue view show the source locator and four purpose-specific rights, all `UNKNOWN`; no fetch, retention, prompt transfer, report export or fact promotion occurs.

**Tech Stack:** Python/FastAPI, Vue 3, unittest, Vitest.

**Spec:** `docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md`, sections 4.1, 4.2 and 5. Source anchors: `docs/d0/source-matrix.md`.

## Global Constraints

- Modify only this project directory; never bulk-delete files or directories.
- Company name remains the only required initial input.
- Catalog leads are not `Source` records, `Evidence`, or `VerifiedFactCard`; live adapter remains closed.
- No source permission is inferred from a public URL or manual reading.
- No derivative product, valuation, backtest or report generation.

## Review Focus

- Ambiguous or unconfirmed company gets no company-specific source leads.
- Another company never inherits the pilot's three filings after name correction.
- Demo mode does not mix official leads with simulation data.
- Every purpose-specific permission remains `UNKNOWN`, including model transfer and report export.
- API response includes generation and catalog version so a UI can reject stale results.

---

### Task 1: Pure catalog

**Files:** `backend/app/source_leads.py`, `backend/tests/test_source_leads.py`.

- [x] Write tests for confirmed pilot, unconfirmed/other company and demo; observe failure.
- [x] Implement immutable metadata and selection with explicit rights gaps.
- [x] Run targeted tests.

### Task 2: API and UI

**Files:** `backend/app/main.py`, `backend/tests/test_run_api.py`, `frontend/src/api/runs.ts`, `frontend/src/App.vue`, `frontend/tests/run-flow.test.ts`.

- [x] Write API and UI tests for source leads and generation scope; observe failure.
- [x] Implement read-only endpoint and display.
- [x] Run backend/frontend tests and build.

### Task 3: Documentation and verification

**Files:** `docs/d0/progress.md`, `README.md`, this plan.

- [x] Document that leads are not admitted evidence and permissions remain unknown.
- [x] Run full suites, inspect Git status and diff, then record the actual results.

## Execution record

2026-11-02：来源线索只读 API 与页面已实现。独立审查发现并修复并发代次变更时的过期来源响应；完整后端 112 项、Vue 组件 21 项、前端 API 6 项通过，生产构建与 `git diff --check` 通过。真实来源权限仍为 `UNKNOWN`。
