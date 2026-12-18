# Current Generation Audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give each task one read-only, current-generation audit view explaining identity, source rights, user evidence, structural gate, local review and report block.

**Architecture:** Repository reads the current run, current-generation records and event metadata, then checks the run generation and input hash again before returning. The response carries IDs and statuses, not raw user statements, source documents or model input. API exposes `/api/v1/runs/{task_id}/audit`; Vue shows a compact trace. This does not admit evidence or change workflow status.

**Tech Stack:** FastAPI/PyMongo, Vue 3, unittest, Vitest.

**Spec:** `docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md`, sections 4–5.

## Global Constraints

- Current generation only; old review, old evidence and old gate must not appear.
- Source leads are metadata only with four unknown rights.
- No raw user text, downloaded PDF, secret or model result in audit summary.
- Report remains blocked; no derivative work.
- Modify only this project directory and never bulk-delete.

## Review Focus

- Input correction removes prior evidence and review from the current audit.
- A concurrent generation change returns a conflict instead of a mixed snapshot.
- Demo task is explicitly labeled and has no real official source leads.
- Structural gate `eligible` is not described as report approval.
- Unknown task returns 404.

---

### Task 1: Repository and API

**Files:** `backend/app/mongo_repository.py`, `backend/app/main.py`, `backend/tests/test_mongo_repository.py`, `backend/tests/test_run_api.py`.

- [x] Write tests for current trace, corrected input, demo and unknown task; observe failure.
- [x] Implement current audit summary and generation consistency check.
- [x] Run targeted backend tests.

### Task 2: UI and verification

**Files:** `frontend/src/api/runs.ts`, `frontend/src/App.vue`, `frontend/tests/run-flow.test.ts`, `docs/d0/progress.md`, `README.md`.

- [x] Write UI test for current audit with source rights and uncorroborated review; observe failure.
- [x] Implement read-only audit display.
- [x] Run full backend/frontend tests and build; inspect diff and document limits.

## Execution record

2026-11-02：审计摘要只返回当前代次的标识、引用和状态，不含用户可编辑商品原文或复核人标识。独立审查发现并修复了复核后的陈旧视图、晚到轮询回退、过期来源响应和审计原文泄漏。完整后端 112 项、Vue 组件 21 项、前端 API 6 项通过，生产构建与 `git diff --check` 通过。
