# Post-Pricing Calculation Tools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build independent, deterministic calculation tools for sensitivities, dated cash flows, enterprise commodity P&L, supplied-scenario evaluation, extreme-loss comparison, and numerical checks.

**Architecture:** Keep the tools below the RiskCase/LLM integration boundary. A code-owned repricer receives explicit scalar factors. Dated signed cash flows form one common ledger. Supplied scenarios run the same deterministic evaluator, and the comparison layer uses only checked results from an identical frozen scenario set. None of these tools enables a product route or invents market or enterprise data.

**Tech Stack:** Python 3.13 standard library; `unittest`.

**Spec:** [Approved Derivative design](../specs/2026-11-06-commodity-derivative-agent-design.md), [calculation checks](../../d0/derivative-calculation-checks.md), and the owner's approval in the 2026-11-08 conversation.

**Execution record (2026-11-08):** Tasks 1–6 were implemented with focused red/green `unittest` runs and a full-suite run. The test suite grew from 160 to 187 tests. The repository sandbox denied creation of `.git/index.lock`, so the changes remain uncommitted; no product/model route was enabled.

## Global Constraints

- RiskCase remains the sole source of external factual input; never create a RiskCase package, enterprise case, market quote, price path, or pressure scenario for this plan.
- Test only dimensionless mathematical identities, signs, accounting invariants, rejection boundaries, and deterministic behavior.
- All product/model/method routes remain `PLANNED`. Numeric tool output is not an approved contract valuation or executable quote.
- Require explicit factor names, bump sizes, cash-flow dates, currencies, IDs, scenario identities and preselected comparison rules. Reject nonfinite values and inconsistent inputs.
- Do not recursively or batch-delete any files or directories.

## Review Focus

- A discontinuous payoff produces unstable finite differences: report bump diagnostics; never silently claim a smooth Greek.
- An unavailable factor domain makes a central bump invalid: reject rather than switching the model or silently altering the bump.
- A paid premium appears twice: reject duplicate cash-flow IDs and keep signed flows in one ledger.
- Different currencies or scenario sets get accidentally summed or compared: reject before producing a ranking.
- A candidate lacks a checked result in a frozen extreme scenario: do not rank it as quantified.

---

### Task 1: Repricing sensitivities

**Files:** Create `backend/app/derivative/sensitivities.py`; test `backend/tests/test_derivative_sensitivities.py`.

**Interface:** `finite_difference(pricer, factors, factor, bump, *, scheme="CENTRAL") -> Sensitivity` with base value, first derivative, central second derivative and half-step diagnostics; `aggregate_sensitivities(legs) -> dict[str, AggregateSensitivity]` sums already checked signed, scaled legs. The pricer is code-owned, and all bumps use the same stated model inputs and caller-controlled random seed.

- [ ] Write tests for linear and quadratic derivatives, true Black-76 forward sensitivity, invalid domain, nonfinite repricing, and signed aggregation.
- [ ] Run `python -m unittest discover -s backend/tests -p test_derivative_sensitivities.py -v`; observe expected failure.
- [ ] Implement the smallest explicit factor-bump engine and aggregation.
- [ ] Run focused and full `unittest` suites; commit.

### Task 2: Dated cash-flow ledger

**Files:** Create `backend/app/derivative/cashflow_ledger.py`; test `backend/tests/test_derivative_cashflow_ledger.py`.

**Interface:** `Cashflow(flow_id, source_id, payment_date, currency, category, amount)` uses signed paid/received amounts; `summarize_cashflows(flows, discount_factors) -> CashflowSummary` returns dated totals, nominal total and PV in one currency.

- [ ] Test explicit same-day aggregation, discounting, duplicate ID rejection, unknown date discount and mixed currency rejection.
- [ ] Run the focused test and observe expected failure.
- [ ] Implement an immutable ledger summary using actual `date` values and explicit discount factors.
- [ ] Run focused and full suites; commit.

### Task 3: Enterprise commodity P&L

**Files:** Create `backend/app/derivative/enterprise_pnl.py`; test `backend/tests/test_derivative_enterprise_pnl.py`.

**Interface:** `calculate_enterprise_pnl(flows) -> EnterprisePnl` groups BUSINESS, EXISTING_PROTECTION, NEW_STRATEGY, PREMIUM, FEE, FUNDING; reports baseline with existing protection, adopted-strategy net, incremental change and category breakdown.

- [ ] Test opposite signed business flows, costs exactly once, protected baseline, duplicate IDs, and missing business component rejection.
- [ ] Run focused test and observe expected failure.
- [ ] Implement by consuming the ledger's validated flows; no new facts or implicit zeros for missing business.
- [ ] Run focused and full suites; commit.

### Task 4: Supplied scenario evaluation and comparison

**Files:** Create `backend/app/derivative/scenario_analysis.py`; test `backend/tests/test_derivative_scenario_analysis.py`.

**Interface:** `evaluate_scenarios(scenarios, code_owned_cashflow_evaluator) -> tuple[ScenarioPnl, ...]` records supplied scenario IDs and checked P&L; `rank_extreme_loss(candidates, frozen_scenario_ids, worst_group_ids, equivalence_tolerance) -> Ranking` compares maximum net loss, worst-group mean loss, then explicit complexity tuple.

- [ ] Test supplied-scenario evaluation with algebraic cash flows, worst-loss precedence, tail tie, simple-strategy tie, missing/extra scenario rejection and no forced winner.
- [ ] Run focused test and observe expected failure.
- [ ] Implement without generating scenarios or consulting LLM; keep rejected candidates out of quantified ranking.
- [ ] Run focused and full suites; commit.

### Task 5: Numerical and accounting checks plus documentation

**Files:** Create `backend/app/derivative/calculation_checks.py`; test `backend/tests/test_derivative_calculation_checks.py`; modify `docs/d0/commodity-pricing-tools.md` and `docs/d0/derivative-calculation-checks.md`.

**Interface:** Check ledger reconciliation, finite price/sensitivity outputs, independent value tolerance and bump convergence diagnostics; return explicit check records without enabling any catalog route.

- [ ] Test an accounting mismatch, nonfinite result, cross-method disagreement, and central-bump instability.
- [ ] Run focused test and observe expected failure.
- [ ] Implement check records and update docs with exact capabilities and remaining integration gaps.
- [ ] Run focused and full suites, `git diff --check`, inspect the diff and commit.

### Task 6: Date-level liquidity demand

**Files:** Create `backend/app/derivative/liquidity.py`; test `backend/tests/test_derivative_liquidity.py`; document the P&L separation in `docs/d0/commodity-pricing-tools.md`.

**Interface:** `LiquidityEvent` is a dated signed cash movement, including refundable margin or collateral. `calculate_liquidity_need(events, initial_cash) -> LiquidityNeed` reports each end-of-day balance and the maximum external funding shortfall; it does not post margin principal to enterprise P&L.

- [ ] Test refundable deposit/release, positive cash offset, duplicate IDs, mixed currency and invalid initial cash.
- [ ] Run the focused test and observe expected failure.
- [ ] Implement only the supplied cash movements; no exchange or OTC margin model.
- [ ] Run focused and full suites, `git diff --check`, inspect the diff and commit if repository metadata is writable.
