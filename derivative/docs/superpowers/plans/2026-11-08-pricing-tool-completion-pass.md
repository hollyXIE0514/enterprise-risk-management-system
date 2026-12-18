# Pricing Tool Completion Pass Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the standalone commodity pricing mathematics without RiskCase, enterprise, or observed market data.

**Architecture:** Keep contract terms and calibration outside these kernels. Each tool takes explicit numeric schedules and documented model assumptions; path-dependent payoff rules are code-owned and reject missing event conventions. Product/model/route catalogs remain `PLANNED` until real terms, independent checks and runtime integration exist.

**Tech Stack:** Python 3.13 standard library, `unittest`.

**Spec:** [approved commodity Derivative design](../specs/2026-11-06-commodity-derivative-agent-design.md) and [pricing tools boundary](../../d0/commodity-pricing-tools.md).

## Global Constraints

- No fabricated RiskCase bundle, enterprise or observed market data, historical backtest, or stress result.
- No LLM-provided executable payoff or silent model substitution.
- Keep product, model, and route support states `PLANNED`.
- Do not delete files or directories in bulk.

## Review Focus

- A futures daily variation margin cash flow must retain the sign of each mark change, even if terminal P&L nets to zero.
- A continuous double barrier must account for between-grid hits and prior touch.
- A path-dependent option must not use future observations at an earlier exercise or choice date.
- A target termination must stop future quantity obligations at the specified event order.
- An operational option must not use future prices in an earlier exercise decision.

---

### Task 1: Daily futures settlement and funding cash flows

**Files:** `backend/app/derivative/pricing_futures.py`, `backend/tests/test_derivative_pricing_futures.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** `price_futures_marks(marks: Sequence[FuturesMark], position_side: str, quantity: float, contract_multiplier: float, funding: Sequence[FundingPeriod] = ()) -> FuturesPrice`. Each mark has time, settlement price and discount factor. Each funding period supplies an explicit balance, spread, interval and discount factor; the kernel does not infer margin balances or interest conventions.

- [x] Write behavior tests for long/short variation signs, discounted cash-flow sum, explicit funding, invalid chronology and nonfinite input.
- [x] Run focused tests and watch missing implementation fail.
- [x] Implement the kernel with dated cash flows and separately reported funding cost.
- [x] Run focused and full Derivative suites.

### Task 2: Continuous double barrier under constant-volatility lognormal paths

**Files:** `backend/app/derivative/pricing_double_barrier.py`, `backend/tests/test_derivative_double_barrier.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** `double_bridge_survival_probability(start, end, lower, upper, volatility, interval) -> float` and `price_continuous_double_barrier(*, initial_level, strike, lower, upper, knock, right, volatility, drift_rate, time_grid, discount_factor, rebate_at_expiry, prior_hit, paths, seed) -> PathPrice`. The bridge uses the two absorbing boundaries; knock-in/out rebates pay at expiry.

- [x] Write behavior tests for crossed endpoints, zero volatility, symmetric reference, knock-in/out parity and prior hit.
- [x] Watch focused tests fail for missing implementation.
- [x] Implement the bridge survival and path value under stated assumptions.
- [x] Run focused and full Derivative suites.

### Task 3: Additional code-owned structured option payoffs

**Files:** `backend/app/derivative/pricing_structured_payoffs.py`, `backend/tests/test_derivative_structured_payoffs.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** Explicit payoff objects for corridor/range accrual, discrete cliquet/reset, and an accumulator with knockout, leverage and target termination. Their `__call__(path)` returns a non-discounted aggregate payoff for an expiry-settled contract. Each rule has explicit fixing indices, equality convention and prior state as applicable.

- [x] Write hand-derived constant-path, event-order, target-stop and invalid-rule tests; watch them fail.
- [x] Implement exact path-state rules without term-text execution.
- [x] Run focused and full Derivative suites.

### Task 4: Simple chooser and compound option models

**Files:** `backend/app/derivative/pricing_nested_options.py`, `backend/tests/test_derivative_nested_options.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** `price_simple_chooser_black76(...) -> PathPrice` and `price_compound_black76(...) -> PathPrice`. Both evaluate the inner European option at the earlier decision date under an explicit flat-volatility forward martingale and caller-supplied discount factors. They do not inspect future prices when choosing or exercising.

- [x] Write tests for time-zero chooser, deterministic compound limit, discount validity and invalid exercise chronology; watch them fail.
- [x] Implement earlier-date conditional inner pricing using the existing Black 76 kernel and path estimator.
- [x] Run focused and full Derivative suites.

### Task 5: Swing and storage on an explicit risk-neutral tree

**Files:** `backend/app/derivative/pricing_operational.py`, `backend/tests/test_derivative_operational.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** `price_swing_tree(root, strike, minimum_exercises, maximum_exercises, discount_factors) -> float` and `price_storage_tree(root, initial_inventory, terminal_inventory, capacity, inject_limit, withdraw_limit, discount_factors, fee_per_unit=0) -> float`. `ScenarioNode` stores an observed-at-node price and probability-weighted children; backward induction optimizes from current observable state only.

- [x] Write hand-derived two-date tree tests showing no future peek, exercise/volume constraints and infeasible state rejection; watch them fail.
- [x] Implement backward induction with explicit probability, chronology and state validation.
- [x] Run focused and full Derivative suites.

### Task 6: Local volatility and two-factor path kernels

**Files:** `backend/app/derivative/pricing_model_paths.py`, `backend/tests/test_derivative_model_paths.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** `price_local_vol_paths(...) -> PathPrice` uses an explicitly code-owned local volatility function with log-Euler steps. `price_two_factor_paths(...) -> PathPrice` uses an exactly stepped Ornstein-Uhlenbeck short factor and Brownian long factor, correlates their increments, and adjusts log levels to caller-supplied forward prices at each grid date. Neither function calibrates model parameters.

- [x] Write tests for flat-volatility reduction, zero-volatility forward repricing, invalid correlation and fixed-seed reproducibility; watch them fail.
- [x] Implement the two model kernels with explicit grid and domain checks.
- [x] Run focused and full Derivative suites.

### Task 7: Record remaining mathematical and contract limitations

**Files:** `docs/d0/commodity-pricing-tools.md`, `docs/superpowers/plans/2026-11-07-commodity-pricing-engines.md`.

- [x] Document exactly what the new kernels calculate and the remaining complex chooser/compound, early-exercise path, local-volatility, multifactor, non-integer swing and storage routes; do not mark any support state enabled.
- [x] Verify the full Derivative suite, all catalog states, and `git diff --check`; commit the reviewed change.

**Review record:** A read-only reviewer found two Important numeric boundary defects: extreme cliquet ratios and extreme mean-reversion OU integrals. Both were reproduced by failing tests, fixed, and included in the full suite. No catalog support state was promoted.

**Verification:** On 2026-11-08 the root Derivative suite passed 138 tests across 19 test files. The catalogs retained 19 planned products, 7 planned models, 10 planned numerical methods, and 18 planned routes. Mathematical-tool checks do not qualify a real contract or enterprise estimate.
