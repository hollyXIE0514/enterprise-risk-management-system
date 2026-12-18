# Commodity Pricing Engines Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement and independently validate the approved product-feature matrix for mainstream commodity futures, forwards, swaps, listed and OTC options, and structured commodity optionality.

**Architecture:** Typed terms describe observation, exercise, payoff, settlement and quantity events without executing source text. The LLM proposes a `pricing_model_id` and `numerical_method_id` from a versioned, verified catalog; deterministic code validates applicability, calibrates and executes that exact approved choice or returns a reason for reselection/suspension. Every engine returns a frozen `ModelRun` with valuation, cash-flow paths, diagnostics and limitations. A versioned matrix controls what may be called supported, while incomplete real-market inputs cause branch-specific suspension.

**Tech Stack:** Python 3.13 and standard-library `unittest` in the standalone core. Add and pin NumPy/SciPy only when a numerical method requires them and the independent project has a tested dependency set; no live market connection.

**Spec:** [Approved Derivative design](../specs/2026-11-06-commodity-derivative-agent-design.md); [RiskCase handoff fields](../../team/2026-11-07-RiskCase交付Derivative输入清单.md).

> **Execution hold (2026-11-07):** Do not create synthetic inputs, simulated market paths or invented benchmark fixtures now. Product features, model applicability and independent-validation methods may be specified without values. Pricing, numerical tests, scenario generation and any support claim wait for authorized RiskCase data and a revised task brief.

> **Revised authorization (2026-11-07):** The project owner now authorizes building standalone pricing tools before RiskCase delivers data. Pure mathematical kernels and tests of analytical identities, limiting cases, and sourced public benchmarks may proceed. Do not fabricate a RiskCase bundle, enterprise exposure, observed market snapshot, backtest, or stress result. Keep every product/model/route `PLANNED` until contract-specific inputs and independent checks are complete. Implement the kernel part of Tasks 3–7 before the RiskCase-dependent adapters and validation steps; the latter remain open.

> **Static progress:** The [product matrix](../../d0/commodity-product-matrix.json), [pricing-model catalog](../../d0/commodity-pricing-model-catalog.json), [product/model/method applicability routes](../../d0/commodity-model-applicability.json) and [term/event specification](../../d0/commodity-term-event-spec.md) define required fields and routing conditions. `backend/app/derivative/term_checks.py` verifies event reference/order structure and leg field bindings; `route_conditions.py` implements five normalized-term predicates and explicitly rejects the other 34 conditions. All entries remain `PLANNED`; no payoff engine, pricing engine or independent numerical validation is complete.

> **Tool-only progress (2026-11-08):** Standalone linear-settlement, analytic option, binomial, combination, discrete path and correlated multi-underlying kernels now exist. Their exact scope and exclusions are in [pricing tools](../../d0/commodity-pricing-tools.md). This does not complete Tasks 3–8: market adapters, contract-specific payoff coverage, calibration, independent validation, enterprise P&L and runtime dispatch remain open, and all routes remain `PLANNED`.

> **Owner priority (2026-11-08):** First complete tool-level calculations for barrier, Asian, lookback, forward-start, ladder, straddle, strangle, strip, strap, shark-fin, butterfly, bull and bear spreads. The first tool pass adds explicit named-leg validation, weighted/seasoned path rules, constant-volatility continuous single-barrier bridge calculation and a restricted event-state/piecewise terminal-payoff interpreter. Exact contract coverage, missing variants and blocked routes are recorded per structure in [pricing tools](../../d0/commodity-pricing-tools.md); no product is promoted from `PLANNED` by this tool pass.

> **Standalone ownership revision (2026-11-08):** Pricing Tasks 1–8 consume Derivative-determined `Exposure` and RiskCase-originated terms/market data through reviewed input adapters. They run from this root, without importing the old shared FastAPI/MongoDB task system. The initial static-progress paragraph above describes a pre-tool snapshot, not the current code state.

> **Further tool-only pass (2026-11-08):** [Pricing tool completion pass](2026-11-08-pricing-tool-completion-pass.md) adds explicit futures mark/funding cash flows, continuous fixed double-barrier bridges, restricted corridor/cliquet/accumulator/deaccumulator payoffs, simple chooser/compound calculations, finite-tree swing/storage decisions, and uncalibrated local-volatility/two-factor path kernels. These are mathematical components only. Tasks 1–8 still require reviewed RiskCase terms and market adapters, calibration, full contract cash flows, independent real-contract validation and runtime model dispatch; all catalog routes remain `PLANNED`.

> **Event/exercise extension (2026-11-08):** [Dated cash-flow and exercise pass](2026-11-08-pricing-event-exercise-pass.md) adds per-observation discounting for code-owned event payments, a discrete first-touch rebate, and prefix-only finite-tree single-exercise valuation. Continuous touch-time payments, actual contract state mapping and calibrated trees remain open.

> **Numerical-method extension (2026-11-08):** [Numerical methods pass](2026-11-08-pricing-numerical-methods-pass.md) adds explicit normal-density quadrature, stable-grid spot-GBM finite differences and held-out least-squares Monte Carlo for vanilla Bermudan exercise. The ten catalog numerical-method names now have restricted mathematical kernels, but this does not enable a product/model/method route or cover every contract feature. The implementation and independent real-input validation steps below remain open.

## Global Constraints

- Product support means complete terms, input gates, independent benchmark or cross-method validation, deterministic reproducibility, and documented success/failure evidence from authorized inputs and rule checks.
- The scope explicitly includes barrier, Asian, lookback, forward-start, ladder, commodity shark-fin, straddle, strangle, strip, strap, butterfly, bull spread and bear spread structures. The named multi-leg structures are defined leg by leg; ladder and shark-fin require exact payoff events from RiskCase.
- The LLM selects a verified mathematical pricing model and numerical method with reasons. Code validates the selection, constructs/calibrates parameters, calculates every price/cash flow/sensitivity/P&L, and independently checks results; no LLM numeric output is accepted.
- Every `ModelProposal` carries an applicability rule ID and rules version. Code rejects any missing, disabled or condition-mismatched product/model/method route before valuation.
- Market, contract and enterprise facts come only from the same frozen RiskCase generation; no self-fetched prices or fabricated term defaults.
- Derivative evaluates each commodity exposure separately; a strategy may have multiple legs within one exposure.
- Unknown/invalid market data suspends only affected branches; research valuation is not a market quote or trading instruction.
- No recursive/batch deletion; no real sensitive data, credentials or restricted source text in tests or Git.

## Review Focus

- American or Bermudan exercise incorrectly routed to a European formula: reject or use an early-exercise engine (`test_exercise_style_routing`).
- Observation at the barrier exactly on the boundary: apply the frozen contract's inclusive/exclusive convention (`test_barrier_boundary`).
- Overnight/holiday fixing absent: follow explicit calendar/fallback terms, never silently copy the previous price (`test_missing_fixing_policy`).
- Accumulator knockout on a double-quantity date: event order must follow the term sheet (`test_accumulator_event_order`).
- Multi-asset correlation matrix is not positive semidefinite: fail calibration, do not produce a price (`test_invalid_correlation_matrix`).

---

### Task 1: Typed terms, event schedule, and support matrix

**Files:**
- Create: `backend/app/derivative/terms.py`
- Create: `backend/app/derivative/product_registry.py`
- Modify: `docs/d0/commodity-product-matrix.json`
- Modify: `docs/d0/commodity-pricing-model-catalog.json`
- Test: `backend/tests/test_derivative_terms.py`
- Modify: `backend/pyproject.toml`

**Interfaces:**
- Consumes: `parse_terms(record: dict) -> InstrumentTerms`, including `instrument_id`, `feature_ids`, `underlying_ids`, dates/calendars, payoff parameters, exercise, settlement, and term version.
- Produces: immutable `InstrumentTerms`, `ProductRegistry` (term/feature lookup and allowed combinations), and versioned `ModelCatalog` with candidate mathematical model IDs, numerical method IDs, assumptions, required inputs and validation evidence; `ProductRegistry.support_status(terms: InstrumentTerms) -> SupportStatus` where status is `SUPPORTED`, `PLANNED`, `INPUT_GAP`, or `UNSUPPORTED_FEATURE_COMBINATION` with reason IDs. A matrix entry starts `PLANNED` and becomes `SUPPORTED` only after its engine and independent validation are present.

- [ ] **Step 1: Write failing tests** for unknown feature, malformed term schedule, missing fixing policy, inconsistent exercise/settlement, untrusted formula string, and `test_exercise_style_routing`.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_terms.py -v`; expect failures.
- [ ] **Step 3: Implement** typed term parser and event ordering, and populate a matrix covering every family and all 13 named option structures in the approved design with explicit allowed feature combinations and model/method catalog entries. Add pinned NumPy/SciPy runtime dependencies; install them only at execution time.
- [ ] **Step 4: Run focused tests and inspect matrix coverage against spec section 2;** expect no listed family without a matrix entry.
- [ ] **Step 5: Commit** terms, matrix, dependencies, and tests.

### Task 2: Frozen market curves and model-run record

**Files:**
- Create: `backend/app/derivative/market.py`
- Create: `backend/app/derivative/model_run.py`
- Test: `backend/tests/test_derivative_market.py`

**Interfaces:**
- Consumes: `build_market(snapshot: dict, terms: InstrumentTerms) -> MarketState`.
- Produces: immutable `MarketState` with aligned curve/vol/correlation inputs and `PricingResult` with value, dated cash flows, sensitivities and diagnostics; `make_model_run(terms, market, method, parameters, result, diagnostics) -> dict` carrying every field-version reference, hash, engine/code/dependency version, random seed and validation status.

- [ ] **Step 1: Write failing tests** for inconsistent as-of times, impossible discount factors, stale term version, `test_invalid_correlation_matrix`, and deterministic model-run serialization.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_market.py -v`; expect failures.
- [ ] **Step 3: Implement** strict curve construction, quote-to-volatility calibration with no-arbitrage checks, interpolation/extrapolation policy recorded in `MarketState`, and model-run metadata; interpolation beyond supplied tenor must be a declared limitation or input gap.
- [ ] **Step 4: Run focused tests and full backend suite;** expect zero failures.
- [ ] **Step 5: Commit** market normalization and records.

### Task 3: Linear futures, forwards and commodity swaps

**Files:**
- Create: `backend/app/derivative/pricing_linear.py`
- Test: `backend/tests/test_derivative_pricing_linear.py`

**Interfaces:**
- Consumes: `price_linear(terms: InstrumentTerms, market: MarketState) -> PricingResult` with signed dated cash flows and present value.
- Produces: futures/forward settlement, fixed-floating commodity swap, basis and index swap legs under the same event/units contract.

- [ ] **Step 1: Write failing tests** for long/short sign reversal, zero-basis matched hedge, nonzero-basis residual, multi-period swap cash-flow sum, and settlement calendar mismatch.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_pricing_linear.py -v`; expect failures.
- [ ] **Step 3: Implement** deterministic dated cash flows and discounted value; preserve margin/funding and transaction costs as separately reported enterprise costs.
- [ ] **Step 4: Run focused tests and full backend suite;** expect zero failures.
- [ ] **Step 5: Commit** linear engine and tests.

### Task 4: Vanilla and early-exercise commodity options

**Files:**
- Create: `backend/app/derivative/pricing_vanilla.py`
- Test: `backend/tests/test_derivative_pricing_vanilla.py`

**Interfaces:**
- Consumes: `price_vanilla(terms: InstrumentTerms, market: MarketState, *, method: str) -> PricingResult`.
- Produces: European, American and Bermudan commodity/commodity-futures options, caps/floors, commodity swaptions and explicit leg composition for straddle, strangle, strip, strap, butterfly, bull spread and bear spread; model/method selection is proposed by the LLM and checked in code, with exercise diagnostics.

- [ ] **Step 1: Write failing tests** for European put-call parity, zero-vol deterministic limit, American value not below same-term European value, Bermudan exercise-date effect, all named multi-leg structures' leg definitions and net cash-flow reconciliation, and `test_exercise_style_routing`.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_pricing_vanilla.py -v`; expect failures.
- [ ] **Step 3: Implement** analytical European cases only where assumptions match; use a validated tree or PDE for early exercise; reject missing volatility/discount inputs and record numerical grid convergence.
- [ ] **Step 4: Cross-check at least two authorized, nondegenerate real contract cases by an independent method, then run focused and full suites;** record agreed tolerance and validation evidence without committing restricted inputs.
- [ ] **Step 5: Commit** vanilla engine and tests; retain real inputs according to their source permissions.

### Task 5: Single-underlying path-dependent options

**Files:**
- Create: `backend/app/derivative/pricing_path.py`
- Test: `backend/tests/test_derivative_pricing_path.py`

**Interfaces:**
- Consumes: `price_path_option(terms: InstrumentTerms, market: MarketState, *, seed: int, paths: int) -> PricingResult`.
- Produces: fixed/floating Asian, single/double barrier, digital, lookback, forward-start, ladder, commodity shark-fin, corridor/range, reset/cliquet, chooser and compound structures under explicit observation and exercise rules. A structure with undefined ladder or shark-fin payoff is rejected as incomplete.

- [ ] **Step 1: Write failing tests** for constant-path closed cash flows, monitoring frequency sensitivity, `test_barrier_boundary`, `test_missing_fixing_policy`, fixed seed reproducibility, confidence interval and increasing-path convergence.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_pricing_path.py -v`; expect failures.
- [ ] **Step 3: Implement** event-driven path valuation; use an appropriate separate early-exercise method for American/Bermudan path contracts, never silently treat them as European.
- [ ] **Step 4: Check authorized Asian and barrier contract cases against independent numerical methods, then run focused and full suites;** require recorded tolerance and zero failures.
- [ ] **Step 5: Commit** path engine, benchmarks and tests.

### Task 6: Spread, basket and multi-underlying options

**Files:**
- Create: `backend/app/derivative/pricing_multi.py`
- Test: `backend/tests/test_derivative_pricing_multi.py`

**Interfaces:**
- Consumes: `price_multi_option(terms: InstrumentTerms, market: MarketState, *, seed: int, paths: int) -> PricingResult`.
- Produces: commodity/calendar spread, basket, best/worst-of and correlation-dependent structures with all underlying curve and fixing IDs.

- [ ] **Step 1: Write failing tests** for zero-spread deterministic limit, basket weights, spread direction, aligned fixing dates, `test_invalid_correlation_matrix`, and fixed-seed reproducibility.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_pricing_multi.py -v`; expect failures.
- [ ] **Step 3: Implement** correlated path generation and dated payoff evaluation; fail when cross-commodity market or correlation inputs are missing, while preserving independent per-exposure strategy design.
- [ ] **Step 4: Cross-check an authorized two-asset contract case using independent quadrature or a separately coded deterministic grid, then run focused/full suites;** require recorded tolerance and zero failures.
- [ ] **Step 5: Commit** multi-underlying engine and tests.

### Task 7: Quantity, termination and operational optionality

**Files:**
- Create: `backend/app/derivative/pricing_structured.py`
- Test: `backend/tests/test_derivative_pricing_structured.py`

**Interfaces:**
- Consumes: `price_structured(terms: InstrumentTerms, market: MarketState, *, seed: int, paths: int) -> PricingResult`.
- Produces: accumulator/deaccumulator, target redemption, swing/flexible delivery and storage/tolling optionality with explicit quantity and early-termination path states.

- [ ] **Step 1: Write failing tests** for target already reached, knockout/quantity doubling event order (`test_accumulator_event_order`), max/min delivery, storage capacity, extreme obligation, fixed seed and degenerate deterministic path cash flows.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_pricing_structured.py -v`; expect failures.
- [ ] **Step 3: Implement** event-state cash flows and appropriate dynamic/least-squares exercise or operational optimization; record model and approximation limits, reject undefined term-sheet events.
- [ ] **Step 4: Validate at least one authorized real contract per family with an independent solver or published mathematical benchmark, then run focused/full suites;** require recorded tolerance and zero failures.
- [ ] **Step 5: Commit** structured engine, benchmarks and tests.

### Task 8: Price dispatch and independent validation gate

**Files:**
- Create: `backend/app/derivative/pricing.py`
- Create: `backend/app/derivative/model_validation.py`
- Test: `backend/tests/test_derivative_pricing_registry.py`
- Modify: `docs/d0/commodity-product-matrix.json`

**Interfaces:**
- Consumes: `price_instrument(terms: InstrumentTerms, market: MarketState, proposal: ModelProposal, validation_profile: dict) -> ModelRun | ModelChoiceRejected | ValuationSuspended`, where the LLM proposal contains `pricing_model_id`, `numerical_method_id`, rationale and assumptions.
- Produces: only `CHECKED` model runs for supported and verified term-feature combinations after code validates the proposed model/method and performs all calculations; every other branch returns a structured rejection or suspension with reasons and data needs. The registry never silently replaces the proposed method.

- [ ] **Step 1: Write failing tests** that every matrix entry claiming `SUPPORTED` has authorized success/failure evidence and a validation profile; unknown LLM model IDs, unsupported combined features, nonconvergence, wrong exercise model or failed independent benchmark return a typed rejection or `ValuationSuspended` without a numeric price.
- [ ] **Step 2: Run** `python -m unittest discover -s backend/tests -p test_derivative_pricing_registry.py -v`; expect failures.
- [ ] **Step 3: Wire** engines and enforce validation status; the matrix may mark a structure `SUPPORTED` only after its corresponding Task 3–7 evidence is present. Store benchmark ID, method, tolerance and limit in the `ModelRun`.
- [ ] **Step 4: Run all pricing tests and the full backend suite;** expect zero failures and zero matrix entries claiming support without validation evidence.
- [ ] **Step 5: Commit** dispatch, gate and final matrix.

**Exit:** Every listed mainstream product family has typed economic terms, a pricing route, independent validation evidence, and a reproducible suspension path for incomplete real inputs.
