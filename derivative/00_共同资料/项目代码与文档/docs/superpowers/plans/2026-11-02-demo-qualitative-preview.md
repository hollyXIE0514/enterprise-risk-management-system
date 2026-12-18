# Demo Qualitative Report Preview Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a demo task show a complete 12-chapter, visibly synthetic qualitative preview while the official report remains blocked.

**Architecture:** A deterministic formatter consumes only the current demo checkpoint, creates a four-step scenario path with source IDs and 12 text chapters, and runs a structural/claim check before return. A read-only repository/API path verifies current task generation and input hash. Vue displays the preview as text, never as untrusted HTML.

**Tech Stack:** Python 3.13, FastAPI, MongoDB, Vue 3, TypeScript, Vitest.

**Spec:** `docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md` (2026-11-02 demo-preview addendum).

## Global Constraints

- Demo preview must never set official `report_status=REPORT_READY` or make `/report` return 200.
- No official filing content or user statements enter the preview.
- No derivative design, pricing, model result, or backtest.
- No recursive deletion; only this project may be modified.

## Review Focus

- Live task and incomplete demo checkpoint get no preview.
- Current generation/input hash must match; stale response is rejected.
- Every chapter is labeled synthetic; no company fact or market price is asserted.
- The demo quantity is visibly labeled `DEMO_ASSUMPTION`; no quantitative result is invented.
- Official report remains 409 and old preview does not survive input correction.

### Task 1: Deterministic preview builder

**Files:** Create `backend/app/demo_report.py`, `backend/tests/test_demo_report.py`.

- [x] Add failing tests for 12 chapters, four-step path, source/claim mapping, synthetic labels, and invalid inputs.
- [x] Implement a pure builder with an explicit validation result.
- [x] Run focused tests.

### Task 2: Current-generation API

**Files:** Modify `backend/app/mongo_repository.py`, `backend/app/main.py`, `backend/tests/test_run_api.py`.

- [x] Add failing API tests for ready/current, live, incomplete, and superseded cases.
- [x] Implement read-only `/api/v1/runs/{task_id}/demo-report-preview` with generation/hash consistency checks.
- [x] Run focused API tests and full backend suite.

### Task 3: User-facing preview

**Files:** Modify `frontend/src/api/runs.ts`, `frontend/src/App.vue`, `frontend/tests/run-flow.test.ts`, docs.

- [x] Add failing component test for labeled 12-chapter display and stale-response clearing.
- [x] Implement typed client and text-only preview view.
- [x] Run component tests, API client tests, build, and diff check.
- [x] Update README and D0 progress with the exact simulation boundary.

2026-11-02：独立审查发现并修复四项问题：缺失/损坏的文件快照、数据库副本与快照不一致、把固定情景主张错误归给数量夹具、页面不显示路径引用及外部更正后旧预览滞留。最终后端 121 项、Vue 组件 24 项、API 客户端 6 项通过，生产构建与 `git diff --check` 通过。正式报告仍关闭。
