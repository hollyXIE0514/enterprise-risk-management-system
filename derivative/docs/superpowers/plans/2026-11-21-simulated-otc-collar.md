# Simulated OTC Collar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add one test-only, one-period OTC collar to the live LLM simulation as a priced, budget-checked candidate.

**Architecture:** Keep the frozen synthetic enterprise assumptions and scenarios. Add a versioned fictional OTC call-ask/put-bid pair with collateral terms; LLM supplies only quantity and quote references. Code validates both legs, prices the European net payoff using Black 76 and independent quadrature, computes scenario P&L and conservative liquidity including short-put collateral, then compares with other eligible candidates and baseline. Formal product status remains `PLANNED`.

**Tech Stack:** Python 3.13 standard library and existing `backend/app/derivative` pricing functions; `unittest`.

**Spec:** User-approved scope in chat, 2026-11-21: first open a collar for the current synthetic chain; missing enterprise/market inputs may be explicit test assumptions.

## Global Constraints

- Keep all new company, quote and collateral values `SYNTHETIC_TEST_ONLY`; never label them real observations or executable quotes.
- No model-generated price, P&L or funds figure; all calculations use code and frozen data.
- Preserve hashes, generation and source status; reject stale or mismatched two-leg terms.
- Do not enable formal `ModelRun` or `DerivativesBundle`; keep route `PLANNED`.
- Do not recursively or bulk delete files.

## Review Focus

- A put bid or call ask from a different term, date or generation must be rejected.
- A collar whose short-put stressed cash requirement exceeds liquidity must be excluded.
- Black 76 and independent quadrature must agree within explicit tolerance.
- The draft must contain two correctly signed legs and remain non-executable.
- Existing future/American call simulation must keep its behavior without collar data.

---

### Task 1: Synthetic quote and term validation

**Files:** `仿真数据/共享补充数据/场外领口测试报价_v1.json`, `backend/app/derivative/simulation_candidates.py`, `backend/tests/test_derivative_simulation_collar.py`

- [x] Add a failing test for a valid one-period call-ask/put-bid pair and invalid mixed or changed terms.
- [x] Run it and observe the intended failure.
- [x] Add test-only quote/collateral fixture and deterministic candidate checks.
- [x] Re-run the focused test.

### Task 2: Pricing and enterprise comparison

**Files:** `backend/app/derivative/simulation_collar.py`, `backend/app/derivative/simulation_evaluation.py`, `backend/tests/test_derivative_simulation_collar.py`

- [x] Add failing tests for analytic vs independent price, three frozen payoff scenarios, and downside funds exclusion.
- [x] Run them red, implement deterministic calculations, and run green.

### Task 3: LLM route, output and documentation

**Files:** `backend/app/derivative/simulation_runner.py`, `backend/app/derivative/simulation_llm.py`, `backend/app/derivative/simulation_output.py`, `仿真数据/run_llm_simulation.py`, `backend/tests/test_derivative_simulation_collar.py`, `仿真数据/README.md`

- [x] Add a failing scripted end-to-end test that proposes and selects a collar, and verifies a two-leg test draft.
- [x] Run red, connect the new quote to the CLI and candidate payload, and run green.
- [x] Run backend and simulation regressions; verify no key, real-data or formal support claim leaks into output.

## Verification

- Relevant tests were observed red before implementation and green afterward.
- Live synthetic LLM acceptance: `仿真数据/LLM仿真_领口验收_20261121_04.json` has a checked OTC collar, eligible enterprise comparison, two-leg candidate draft, and `TEST_COMPLETE` test status. Its formal bundle remains `SUSPENDED`.
