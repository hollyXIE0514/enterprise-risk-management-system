# RiskPath Schema Guard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the D0 RiskPath contract reject unsupported direct-source claims and unqualified conditional claims.

**Architecture:** Keep the existing draft 2020-12 JSON Schema as the contract. Add schema-validation tests using the official `jsonschema` package as a test-only dependency. Strengthen only RiskCase `RiskPathStep` conditions; leave derivative design and pricing untouched.

**Tech Stack:** Python 3.13, unittest, jsonschema 4.26.0, JSON Schema draft 2020-12.

**Spec:** `docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md` §4.3 and §5.

## Global Constraints

- Do not promote demo assumptions, user statements, or conditional inferences to independently verified facts.
- Do not fetch or retain official source contents; source rights remain unknown.
- Modify only files inside this project; no recursive deletion.

## Review Focus

- A `DIRECT_SOURCE` step without a source reference must fail validation.
- A `USER_PROVIDED` step without a user input reference must fail validation.
- A `CONDITIONAL_INFERENCE` step missing premises or unknown conditions must fail validation.
- The existing synthetic qualitative example must remain valid.
- The schema remains structural: it cannot validate whether a reference is genuine or licensed.

### Task 1: Pin test validator and add red tests

**Files:** Modify `backend/pyproject.toml`; create `backend/tests/test_d0_contract_schema.py`.

- [x] Add `jsonschema==4.26.0` under test dependencies and install in project venv.
- [x] Test the synthetic example and mutations of all four RiskPath steps with `Draft202012Validator` and `FormatChecker`.
- [x] Run the focused test and observe failures for unsupported references or missing inference conditions.

### Task 2: Strengthen RiskPathStep contract

**Files:** Modify `docs/d0/agent-bundles.v1.schema.json`, `docs/d0/contracts.md`, `docs/d0/progress.md`.

- [x] Add conditional JSON Schema constraints for direct/user references and conditional premises/unknowns.
- [x] Run the focused test, then the full backend suite.
- [x] Update contract and progress notes to distinguish structural validation from evidence verification.
- [x] Run `git diff --check` and inspect `git status`.

2026-11-02：先运行失败测试，发现旧 Schema 接受 12 个缺引用或缺前提的变体；修改后聚焦测试 4 项、后端全量 116 项通过。另补 D0 验收样例对照。Schema 保持草案状态，来源和业务复核尚未完成。
