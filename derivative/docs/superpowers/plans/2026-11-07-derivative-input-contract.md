# Derivative Input Contract Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Freeze and validate the versioned RiskCase → Derivative input, lineage, product-specific data gaps, and supplement request contract.

**Architecture:** RiskCase publishes a `CaseAnalysisBundle` plus a strongly linked `DerivativeInputBundle`; Derivative validates and normalizes both before any product decision. The original D0 v1 schema remains readable; v2 adds typed cash-flow, term, market, contracting-context and provenance records and stable package IDs. Data-dependent consumer execution waits for authorized RiskCase delivery.

**Tech Stack:** Python 3.13, JSON Schema 2020-12 and root-local `unittest`; add `jsonschema` to the standalone project only when executable schema validation is implemented. FastAPI/MongoDB integration is external.

**Spec:** [Approved Derivative design](../specs/2026-11-06-commodity-derivative-agent-design.md); [RiskCase handoff fields](../../team/2026-11-07-RiskCase交付Derivative输入清单.md).

> **Execution hold (2026-11-07):** The project owner has ruled out synthetic inputs and simulated data for now. Do not execute tasks that create fixtures, invented enterprise/market values or mock RiskCase bundles. Before RiskCase supplies authorized real data, only the static field dictionary, conditional requirement matrix, schema structure and version/lineage rules may be prepared. Rewrite the data-dependent test steps against the accepted real delivery before executing this plan.

> **Static progress:** [v2 input/output Schema draft](../../d0/agent-bundles.v2.schema.json) and the two [RiskCase handoff](../../team/2026-11-07-RiskCase交付Derivative输入清单.md) [documents](../../team/2026-11-07-RiskCase交付Derivative字段与口径.md) define the no-data handoff, including per-counterparty `contracting_contexts[]`. Task 1's real-input review/tests and Tasks 2–4's consumer code remain open. RiskCase must review field feasibility before the schema is frozen.

> **Standalone ownership revision (2026-11-08):** The root draft now receives `exposure_inputs[]` as raw RiskCase material and produces `exposure_assessments[]` and determined `exposures[]` from Derivative. Replace every Task 1–4 assumption that RiskCase already supplied net `Exposure`. This draft awaits cross-role review and authorized real input; the old shared FastAPI/MongoDB integration convention is not a dependency of this standalone core.

## Global Constraints

- RiskCase is Derivative's only external data entry point; Derivative may derive values but must not fetch external facts directly.
- Process each commodity exposure separately; multi-leg strategies may cover one exposure, with no cross-exposure joint optimization.
- Unknown values remain `UNKNOWN`; user-provided uncorroborated inputs produce conditional research only.
- Every result binds `task_id`, `company_id`, `generation_id`, `input_version`, `input_hash`, and stable bundle IDs; never mix versions.
- No recursive/batch deletion; no credentials or real sensitive data in Git; real source use remains blocked until its specific permissions are known.

## Review Focus

- Same ticker but different legal entity: reject cross-company references (`test_wrong_company_reference`).
- Tonnes versus kilograms or RMB per tonne versus RMB per kilogram: normalize or reject, never silently combine (`test_unit_mismatch`).
- A market point published after the frozen `as_of`: reject look-ahead (`test_future_quote_time`).
- A quote with `MODEL_TRANSFER=UNKNOWN`: reject use by an external LLM while allowing permitted deterministic calculation (`test_unknown_model_permission`).
- A supplement from a new generation linked to an old term sheet: reject mixed versions (`test_mixed_generation_supplement`).

---

### Task 1: Review v2 envelope against authorized RiskCase delivery

**Files:**
- Modify: `docs/d0/agent-bundles.v2.schema.json`
- Use: authorized RiskCase delivery from a rights-approved local location outside Git
- Test: `backend/tests/test_derivative_input_schema.py`
- Modify: `docs/d0/contracts.md`

**Interfaces:**
- Consumes: v1 common envelope and `RiskPath`; no production RiskCase module changes.
- Produces: `CaseAnalysisBundle.bundle_id`, `DerivativeInputBundle.case_bundle_id`, raw `exposure_inputs[]`, `terms_catalog[]`, `market_snapshots[]`, `history_sets[]`, `stress_boundaries[]`, `contracting_contexts[]`, `source_refs[]`, `permission_records[]`, `enterprise_constraints`, and `data_gaps[]`; stable IDs and field-level provenance are required. Conditional feature records include all 13 named option structures, fixing/disruption rules, seasoned path state, physical/quantity limits, collateral path and quote conventions from the handoff matrix. Contracting contexts supply the legal and operational terms needed for a complete draft.

- [ ] **Step 1: After authorized RiskCase delivery, write failing schema and cross-reference tests** for its actual bundle; test missing IDs, untyped amounts and unknown-value rules only on rights-approved records or independently defined structural conditions. Never commit enterprise or market values.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_input_schema.py -v`; verify the failure concerns the intended contract rule.
- [ ] **Step 3: Refine the existing v2 Schema** to match the accepted delivery; preserve timestamp, unit, source, permission and stable ID requirements. Record any RiskCase field changes in `contracts.md`.
- [ ] **Step 4: Re-run focused tests and the root Derivative suite;** require v2 structural and cross-reference checks to pass. The old shared-project `test_d0_contract_schema.py` has not been migrated.
- [ ] **Step 5: Commit** schema, tests and contract note; keep the real input outside Git.

### Task 2: Validate lineage, chronology, and units

**Files:**
- Create: `backend/app/derivative/input_validation.py`
- Test: `backend/tests/test_derivative_input_validation.py`

**Interfaces:**
- Consumes: `validate_input(case_bundle: dict, input_bundle: dict, *, intended_use: str) -> tuple[InputIssue, ...]` where `InputIssue` has `code`, `field_path`, `reference_id`, `detail`.
- Produces: a zero-issue validated input or explicit issues; code never turns an unknown permission into allowed.

- [ ] **Step 1: Write failing tests** `test_wrong_company_reference`, `test_unit_mismatch`, `test_future_quote_time`, `test_unknown_model_permission`, plus wrong generation/hash and missing evidence ID.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_input_validation.py -v`; expect import failure or assertion failures.
- [ ] **Step 3: Implement** `validate_input(...)` with normalized dimension checks (quantity, price, currency, dates), exact ID joins and intended-use rights checks. Keep validation pure; no source fetching or silent repairs.
- [ ] **Step 4: Run focused tests and full** `python -m unittest discover -s backend/tests -p 'test_derivative*.py' -q` from the new root; expect zero failures.
- [ ] **Step 5: Commit** validation and tests.

### Task 3: Determine exposure from business records and existing protection

**Files:**
- Create: `backend/app/derivative/exposure.py`
- Test: `backend/tests/test_derivative_exposure.py`

**Interfaces:**
- Consumes: `determine_exposures(case_bundle: dict, input_bundle: dict) -> ExposureDetermination` and `cashflow_at(exposure: Exposure, market_fixings: dict) -> tuple[Cashflow, ...]`; `ExposureDetermination` contains `assessments: tuple[ExposureAssessment, ...]` and `exposures: tuple[Exposure, ...]`.
- Produces: one assessment per `exposure_input_id` with `DETERMINED`, `INPUT_GAP` or `DIRECTION_CONFLICT`; only determinable immutable `Exposure` objects carry an `exposure_id`, source input IDs, risk path, business/hedge legs, price-sensitive quantity bounds, pricing and dates/units/currency provenance. An input group may split, and several groups may combine only with explicit source mapping. `Cashflow` has date/currency/amount/source-leg ID.

- [ ] **Step 1: Write failing structural and authorized-data tests** for purchase versus sale signs, locked-price portions, pass-through, inventory, variable quantity bounds, natural offset and existing hedge without double counting, `test_unit_mismatch`, missing fixing, an input group without enough evidence, and RiskPath direction conflicting with checked contract evidence. Do not build a synthetic RiskCase bundle.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_exposure.py -v`; expect failures.
- [ ] **Step 3: Implement** independent field-by-field exposure determination, immutable typed records and a restricted price-formula representation (index fixing, weighted average, fixed amount, arithmetic spread); reject arbitrary executable expressions. Unknown quantity/term/pricing stays a gap, not zero or a fabricated exposure.
- [ ] **Step 4: Run focused tests and full backend suite;** expect zero failures.
- [ ] **Step 5: Commit** exposure normalization and tests.

### Task 4: Product-specific readiness and versioned supplement request

**Files:**
- Create: `backend/app/derivative/data_requirements.py`
- Test: `backend/tests/test_derivative_data_requirements.py`
- Modify: `docs/d0/agent-bundles.v2.schema.json`

**Interfaces:**
- Consumes: `required_inputs(assessment: ExposureAssessment, exposure: Exposure | None, term_record: dict | None, input_bundle: dict) -> tuple[DataNeed, ...]`; `term_record` uses the v2 schema fields and is parsed into `InstrumentTerms` by the later pricing plan. An `INPUT_GAP` assessment has no required `Exposure`.
- Produces: `supplement_request(input_bundle: dict, needs: tuple[DataNeed, ...]) -> dict` with old version/hash, `exposure_input_id` and `risk_path_id` for pre-determination gaps, optional derived `exposure_id` for later product gaps, optional term/product ID, field path, unit/period, purpose, source/rights requirement and blocking status.

- [ ] **Step 1: Write failing tests** for missing volatility only blocking option valuation, absent futures settlement blocking futures cash flow, unavailable OTC exercise schedule, missing past barrier/fixing state or storage capacity blocking only the relevant branch, `test_mixed_generation_supplement`, and a complete branch returning no needs.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_data_requirements.py -v`; expect failures.
- [ ] **Step 3: Implement** the data-needs table by term feature and versioned request/response checks; a new bundle must carry a new `generation_id` and `input_hash` with immutable prior bundle reference.
- [ ] **Step 4: Run focused tests, v2 schema tests, and full backend suite;** expect zero failures.
- [ ] **Step 5: Commit** readiness rules, supplement contract, and tests.

**Exit:** RiskCase can implement against the handoff documents and reviewed v2 Schema; Derivative can consume, reject and request new data without fetching external facts.
