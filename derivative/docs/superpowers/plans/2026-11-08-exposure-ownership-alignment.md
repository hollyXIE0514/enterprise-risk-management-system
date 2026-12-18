# Exposure Ownership Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align the standalone Derivative draft contract with RiskCase supplying original evidence and Derivative determining commodity `Exposure`.

**Architecture:** Keep `DerivativeInputBundle` as the sole external-data entry point, with `exposure_inputs[]` grouping raw business records by risk path and commodity. Put determined `exposures[]` and one `exposure_assessments[]` result per input group in `DerivativesBundle`; an assessment can report a gap or conflict without inventing an exposure. Update the existing report handoff gate to cover these output records, while retaining every product/model/route in `PLANNED`.

**Tech Stack:** Markdown, JSON Schema 2020-12 draft, Python 3.13 standard library and `unittest`; no real or simulated enterprise/market input.

**Spec:** [2026-11-08 diagnosis-to-exposure responsibility](../specs/2026-11-08-risk-diagnosis-to-exposure-handoff.md), [standalone project design](../specs/2026-11-08-derivative-standalone-project-design.md).

## Global Constraints

- Preserve RiskCase as the only external source, field provenance, permissions and generation binding.
- Keep the revised v2 contract a draft pending RiskCase and integration-owner review; do not mark products supported.
- Do not create RiskCase data bundles, enterprise/market observations, or synthetic stress cases.
- No batch or recursive deletion; retain the nested migration source unchanged.

## Review Focus

- One raw group cannot be interpreted as a verified net exposure without Derivative assessment.
- A missing raw business field still has a risk-path/input-group anchor for a supplement request.
- A derived exposure absent from recommendations is rejected even if all other records are present.
- A risk group with only gaps is represented without a fabricated `exposure_id`.
- Existing term, model and numerical gates remain fail closed.

---

### Task 1: Revise the draft ownership contract

**Files:** `docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md`, `docs/superpowers/specs/2026-11-06-commodity-derivative-agent-design.md`, `docs/d0/contracts.md`, `docs/d0/agent-bundles.v2.schema.json`, `docs/d0/derivative-input-field-dictionary.md`, `docs/d0/derivative-contract-handoff.md`.

- [x] Define `exposure_inputs[]` as RiskCase's raw, sourced business grouping and `exposures[]`/`exposure_assessments[]` as Derivative output.
- [x] Keep incomplete groups addressable by `exposure_input_id` and `risk_path_id`; do not require a provisional net exposure.
- [x] Parse the revised Schema as JSON and check its references and required properties structurally.

### Task 2: Revise RiskCase handoff and implementation plans

**Files:** `docs/team/2026-11-07-RiskCase交付Derivative输入清单.md`, `docs/team/2026-11-07-RiskCase交付Derivative字段与口径.md`, `docs/d0/commodity-product-readiness-matrix.md`, the three imported 2026-11-07 plans, `README.md`, `AGENT.md`.

- [x] Preserve all requested raw fields while replacing language that assigns net-exposure production to RiskCase.
- [x] Change the input plan from parsing ready-made exposures to determining them from raw records; mark its data-dependent steps pending owner input.
- [x] Replace the old shared-service integration task with a standalone Derivative entry and a later external adapter.
- [x] Check root entry links and leave the contract visibly pending cross-role review.

### Task 3: Align the static report handoff gate

**Files:** `backend/app/derivative/gates.py`, `backend/tests/test_derivative_gates.py`.

- [x] Write ID-only structural tests that fail under the old input-`exposures[]` coverage rule.
- [x] Validate one assessment per `exposure_input_id`, assessment references to derived exposures, and recommendation coverage of derived output exposures.
- [x] Run focused and full Derivative tests; verify all catalog states remain `PLANNED`, then commit reviewed changes.

**Verification:** On 2026-11-08, the root suite passed 107 tests; the revised Schema parsed and all 193 local `$ref`s resolved. The product, model and route catalogs retained 19 `PLANNED` support states. These are structural and mathematical checks, not an accepted RiskCase handoff or live enterprise valuation.
