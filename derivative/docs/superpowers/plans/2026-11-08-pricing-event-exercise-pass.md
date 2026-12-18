# Pricing Event Cash Flow and Exercise Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add reusable dated-payment and path-dependent exercise kernels to the standalone commodity pricing tools.

**Architecture:** A path event callback receives only the observed prefix and yields that date's cash flow, which is discounted separately. A finite risk-neutral tree evaluates exercise against continuation from each node using the prefix available at that node. Both callbacks must be code-owned and contract-verified before use with RiskCase data.

**Tech Stack:** Python 3.13 standard library and `unittest`.

**Spec:** [commodity Derivative design](../specs/2026-11-06-commodity-derivative-agent-design.md) and [tool boundary](../../d0/commodity-pricing-tools.md).

## Global Constraints

- Do not create RiskCase, enterprise, observed market, stress or backtest records.
- Do not execute LLM or RiskCase source text as payoff code.
- Leave product/model/route support states `PLANNED`.

## Review Focus

- A cash flow paid at a barrier touch uses that date's discount factor, not expiry's.
- A callback at time index `i` sees only levels `0..i`.
- An exercise at a node compares its current payoff with probability-weighted continuation, without future prices.
- Invalid probability trees, event schedules, or nonfinite cash flows fail closed.

---

### Task 1: Dated event cash flows

**Files:** `backend/app/derivative/pricing_event_cashflows.py`, `backend/tests/test_derivative_event_cashflows.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** `price_lognormal_event_cashflows(initial_level, drift_rate, volatility, time_grid, discount_factors, event_cashflow, *, paths, seed) -> PathPrice`; `event_cashflow(prefix)` is called at each observed date and returns the amount paid then. `FirstTouchRebate` is a code-owned rule for a fixed up/down barrier, one payment at first touch and explicit prior-hit/equality semantics.

- [x] Add hand-derived zero-volatility discount and prefix-visibility tests; watch them fail.
- [x] Implement event evaluation and first-touch rebate without using future levels.
- [x] Run focused and full Derivative suites.

### Task 2: Path-dependent exercise on a probability tree

**Files:** `backend/app/derivative/pricing_path_exercise.py`, `backend/tests/test_derivative_path_exercise.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** `price_path_exercise_tree(root: ScenarioNode, exercise_indices: Sequence[int], discount_factors: Sequence[float], exercise_value: Callable[[tuple[float,...]], float]) -> float`. The payoff receives only a prefix through the current node; terminal index must be an allowed exercise date.

- [x] Add tests for European versus early exercise, Asian prefix payoff, invalid dates and nonfinite payoff; watch them fail.
- [x] Implement backward induction with prefix-only code-owned payoff access.
- [x] Run focused and full Derivative suites.

### Task 3: Documentation and verification

**Files:** `README.md`, `AGENT.md`, `docs/d0/commodity-pricing-tools.md`.

- [x] State exact coverage and unimplemented contract/model variants; retain `PLANNED` states.
- [x] Run full tests and staged diff checks, review, and commit.

**Review record:** A read-only reviewer found that a negative terminal exercise payoff could be returned as a negative option value. A failing test reproduced it, and the holder's lapse value of zero now enters the terminal decision.

**Verification:** On 2026-11-08, 146 root Derivative tests passed across 21 files. Every catalog product, model, method and route remains `PLANNED`. These kernels do not establish actual contract support.
