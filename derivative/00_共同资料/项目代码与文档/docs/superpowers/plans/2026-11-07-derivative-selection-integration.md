# Derivative Selection and Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn verified product valuations into a complete per-exposure commodity derivative contract draft, with extreme-market checks and an auditable `DerivativesBundle` consumable by DerivReport and the existing run system.

**Architecture:** The LLM proposes candidate products and selects a verified pricing model and numerical method from licensed RiskCase facts and versioned catalogs. Deterministic code validates model applicability, calculates every price and business/strategy cash flow under one frozen scenario set, and checks the results. A ranking gate compares maximum enterprise net loss first, worst-tail average loss second, and strategy complexity when effects are equivalent. The selected structure becomes a complete contract draft; DerivReport receives the checked bundle for report writing and presentation. Data-dependent execution waits for authorized RiskCase delivery.

**Tech Stack:** Python 3.13, existing FastAPI/MongoDB/Redis worker conventions, NumPy/SciPy from the pricing plan, `unittest`, JSON Schema v2.

**Spec:** [Approved Derivative design](../specs/2026-11-06-commodity-derivative-agent-design.md); [RiskCase handoff fields](../../team/2026-11-07-RiskCase交付Derivative输入清单.md). Depends on [input contract plan](2026-11-07-derivative-input-contract.md) and [pricing plan](2026-11-07-commodity-pricing-engines.md).

> **Execution hold (2026-11-07):** The project owner has ruled out synthetic inputs and simulated data for now. Do not run a mock RiskCase package, invented strategy cash flows, generated market scenarios or synthetic end-to-end flow. Keep the ranking and integration design, but execute its data-dependent tasks only after the authorized RiskCase delivery is accepted and this plan is revised to use it.

> **Static progress:** The [calculation and check protocol](../../d0/derivative-calculation-checks.md), [contract completeness rules](../../d0/derivative-contract-completeness.json), [DerivReport handoff](../../d0/derivative-contract-handoff.md) and [v2 output Schema draft](../../d0/agent-bundles.v2.schema.json) define LLM model proposals, code-only calculations, versioned contract drafts and checked analysis-result references. `gates.py` and `term_checks.py` now perform fail-closed reference, event-order and exact field-binding checks. Payoff semantics, venue legal interpretation, numerical and ranking verifiers, pricing, candidate selection, contract generation and pipeline integration have not been implemented.

## Global Constraints

- One recommendation set per commodity `exposure_id`; multi-leg hedges are allowed within it; no cross-exposure joint optimization.
- First compare enterprise commodity net P&L under frozen severe scenarios, not a product's isolated profit; maximum net loss is primary, worst-tail mean secondary.
- Backtest dates, scenarios, rebalance rule, tail group and equivalence tolerance are frozen before observing candidate outcomes; no future data in historical replay.
- The LLM proposes product, pricing model and numerical method from verified catalogs and explains the choice; code validates applicability, calibrates and computes every numerical value. Failed or unpriced candidates cannot be called numerically optimal.
- Derivative creates the complete per-exposure `DerivativeContractDraft`; DerivReport writes, organizes and checks the report but never fills missing contract terms or recalculates prices.
- A selected proposal may require several separately signed draft documents; `selected_contract_draft_ids` must enumerate them all and each must pass contract completeness. `COMPLETE_FOR_REVIEW` is a term gate, while `QUANTIFIED` also requires checked model runs and enterprise P&L/stress results.
- A supplement creates a new generation; old recommendations, model runs and reports cannot publish as current.
- No recursive/batch deletion, live trading, market-quote claims, secrets or real sensitive data in Git.

## Review Focus

- Product profit hides a larger business loss: rank by combined enterprise P&L (`test_product_gain_business_loss`).
- Worst historical day selected after seeing a strategy: reject changing the frozen scenario suite (`test_scenario_selection_is_frozen`).
- Backtest uses the settlement published after trade time: reject look-ahead (`test_backtest_vintage_cutoff`).
- Two strategies tie on loss but one has hidden double-quantity obligation: complexity and stress accounting must expose it (`test_structured_obligation_tiebreak`).
- A new RiskCase version arrives during computation: old generation cannot save or return as current (`test_stale_bundle_cannot_publish`).

---

### Task 1: Enterprise commodity P&L ledger

**Files:**
- Create: `backend/app/derivative/pnl.py`
- Create: `backend/app/derivative/scenarios.py` (the immutable `Scenario` record; suite construction follows in Task 2)
- Test: `backend/tests/test_derivative_pnl.py`

**Interfaces:**
- Consumes: `evaluate_pnl(exposure: Exposure, strategy: tuple[InstrumentTerms, ...], scenario: Scenario) -> PnlBreakdown`.
- Produces: dated business, existing-hedge and proposed-hedge cash flows; premium, fees, financing, basis, residual exposure and net enterprise P&L with unit/currency conversions traced to source fields.

- [ ] **Step 1: Write failing tests** for purchase/sale opposite signs, unhedged versus futures versus protective option, premium and financing paid once, existing hedge not double-counted, and `test_product_gain_business_loss`.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_pnl.py -v`; expect failures.
- [ ] **Step 3: Implement** a dated cash-flow ledger using `cashflow_at` from the input plan and checked instrument cash flows from the pricing plan; reject mismatched commodity, unit or settlement dates.
- [ ] **Step 4: Run focused tests and full backend suite;** expect zero failures.
- [ ] **Step 5: Commit** P&L ledger and tests.

### Task 2: Frozen severe-scenario suite and honest replay

**Files:**
- Modify: `backend/app/derivative/scenarios.py`
- Create: `backend/app/derivative/backtest.py`
- Test: `backend/tests/test_derivative_backtest.py`

**Interfaces:**
- Consumes: `freeze_scenarios(input_bundle: dict, exposure: Exposure, protocol: EvaluationProtocol) -> ScenarioSuite`; `backtest(exposure, strategy, suite, protocol) -> BacktestResult`.
- Produces: version/hash-stamped observed extreme windows and hypothetical stress paths; per-path enterprise P&L and diagnostics. `EvaluationProtocol` fixes horizon, rebalance rule, tail-group definition, equivalence tolerance, costs and data-vintage cutoff before pricing candidates.

- [ ] **Step 1: Write failing tests** `test_scenario_selection_is_frozen`, `test_backtest_vintage_cutoff`, missing-history gap, price jump/basis widening, and equal-market paths giving equal unhedged P&L.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_backtest.py -v`; expect failures.
- [ ] **Step 3: Implement** immutable suite construction from RiskCase data and deterministic replay; derive extra stress paths from supplied data ranges without adding external facts, and report observed versus hypothetical cases separately.
- [ ] **Step 4: Run focused tests and full backend suite;** expect zero failures.
- [ ] **Step 5: Commit** scenario/replay modules and tests.

### Task 3: LLM candidate and pricing-model adapter with bounded catalogs

**Files:**
- Create: `backend/app/derivative/proposals.py`
- Test: `backend/tests/test_derivative_proposals.py`

**Interfaces:**
- Consumes: `propose_strategies(case_bundle: dict, input_bundle: dict, exposure: Exposure, product_catalog: ProductRegistry, model_catalog: ModelCatalog, model_client) -> tuple[Proposal, ...]`.
- Produces: candidate strategy IDs, term IDs, exposure mapping, qualitative suitability rationale, rejected constraint IDs and data needs; for each priced leg, an explicit `pricing_model_id`, `numerical_method_id`, assumptions and rationale. Never outputs prices or invented market fields.

- [ ] **Step 1: Write failing tests** for an unauthorized field excluded from model input, fabricated instrument/model/method ID rejected, wrong risk direction rejected, multiple legs on one exposure accepted, invalid model applicability rejected for reselection, and a model outage yielding a transparent non-success result.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_proposals.py -v`; expect failures.
- [ ] **Step 3: Implement** a strict JSON response adapter with allowlisted product/term/model/method IDs and provenance-safe, permission-checked input projection; the model may request new data or reselect after a code rejection but cannot create facts, quotes or calculations.
- [ ] **Step 4: Run focused tests and full backend suite;** expect zero failures.
- [ ] **Step 5: Commit** adapter and tests.

### Task 4: Validated ranking, complexity and explanation gate

**Files:**
- Create: `backend/app/derivative/selection.py`
- Test: `backend/tests/test_derivative_selection.py`

**Interfaces:**
- Consumes: `rank_strategies(results: tuple[BacktestResult, ...], protocol: EvaluationProtocol, constraints: dict) -> SelectionResult`.
- Produces: first choice, alternatives, excluded/suspended branches, maximum net loss, worst-tail mean, normal-scenario P&L, explicit complexity factors and a rank trace that the LLM explanation cannot override.

- [ ] **Step 1: Write failing tests** for the worse ordinary-profit strategy winning because it has lower severe loss, worst-tail mean deciding a primary tie, simpler hedge deciding an equivalence tie, `test_structured_obligation_tiebreak`, and no validated candidates yielding no forced winner.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_selection.py -v`; expect failures.
- [ ] **Step 3: Implement** lexicographic ranking using the frozen protocol and constraint checks. Record each complexity input separately (legs, path features, monitoring, model limits, operational obligations); reject an LLM explanation inconsistent with rank or numbers.
- [ ] **Step 4: Run focused tests and full backend suite;** expect zero failures.
- [ ] **Step 5: Commit** ranking and tests.

### Task 5: Contract draft and DerivativesBundle producer on authorized data

**Files:**
- Create: `backend/app/derivative/pipeline.py`
- Create: `backend/app/derivative/cli.py`
- Use: authorized RiskCase input and rights-approved output location outside Git
- Test: `backend/tests/test_derivative_pipeline.py`
- Modify: `docs/d0/agent-bundles.v2.schema.json`

**Interfaces:**
- Consumes: `run_derivative(case_bundle: dict, input_bundle: dict, model_client, protocol: EvaluationProtocol) -> dict`.
- Produces: versioned `DerivativesBundle` with a complete per-exposure `DerivativeContractDraft`, proposals, selection, branch statuses, model runs, backtests, limitations, field refs and supplement requests; CLI accepts only authorized RiskCase inputs once available. A contract with missing mandatory economic, legal or operational terms is `CONTRACT_INCOMPLETE`, never labeled complete.

- [ ] **Step 1: After authorized RiskCase delivery, write tests** for real purchase and sale exposures, mixed quantified/suspended branches, missing mandatory contract terms, no valid RiskPath, `test_stale_bundle_cannot_publish` at output identity checks, and schema validation of rights-approved outputs kept outside Git.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_pipeline.py -v`; expect failures.
- [ ] **Step 3: Implement** pipeline orchestration and CLI; build each selected contract draft from checked terms and RiskCase contracting context, verify all output numbers trace to a checked `ModelRun` and current input references, and never convert a data gap to a fake zero.
- [ ] **Step 4: Run focused tests, full backend suite and the CLI twice on the same authorized input;** expect identical hashes/results for a fixed seed and zero failures.
- [ ] **Step 5: Commit** pipeline, schema and tests; keep real enterprise input and output outside Git.

### Task 6: Existing task-system adapter and current-generation read boundary

**Files:**
- Create: `backend/app/derivative/run_adapter.py`
- Test: `backend/tests/test_derivative_run_adapter.py`
- Modify: `backend/app/mongo_repository.py`
- Modify: `backend/app/main.py`
- Modify: `docs/d0/acceptance-traceability.md`

**Interfaces:**
- Consumes: `save_derivative_result(task_id, generation_id, input_hash, lease_token, bundle) -> bool` from repository and `GET /api/v1/runs/{task_id}/derivatives`.
- Produces: current-generation persisted bundle or explicit 409 gap; a stale worker write is rejected atomically and never returned. Live execution waits for an actual RiskCase v2 producer; demo and old user-evidence candidate cannot be promoted to a formal RiskCase bundle.

- [ ] **Step 1: Write failing integration tests** for valid current-generation save/read, duplicate idempotent save, `test_stale_bundle_cannot_publish`, source/term update invalidating result, demo isolation, and real task without RiskCase v2 returning 409.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_run_adapter.py -v`; expect failures.
- [ ] **Step 3: Implement** transaction/CAS persistence keyed by task+generation+bundle ID, read-time version recheck and API response; update traceability with actual local test evidence and unclosed real-source conditions.
- [ ] **Step 4: Run focused/full backend suites; with MongoDB/Redis available, run integration tests on authorized RiskCase input;** expect zero failures and no formal report publication from incomplete contracts.
- [ ] **Step 5: Commit** adapter, API, tests and acceptance record.

**Exit:** Authorized RiskCase input can produce a validated per-exposure contract draft and `DerivativesBundle` with reproducible prices, enterprise P&L and extreme-market ranking; incomplete terms or missing rights produce explicit gaps rather than a purported complete contract.
