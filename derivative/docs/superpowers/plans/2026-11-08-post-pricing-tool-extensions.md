# Post-Pricing Tool Extensions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the independent calculation layer with dated payoff settlement, standard and bucketed Greeks, supplied-history replay, hedge-effect metrics, and a generic collateral requirement adapter.

**Architecture:** Build on the previously added pure sensitivity, cash-flow, P&L, scenario and liquidity primitives. All external facts, observation dates, cash requirements and scenario sets remain explicit inputs. Product-specific rules are code-owned; RiskCase/LLM text is never executed. These modules do not turn any `PLANNED` product route into an enabled route.

**Tech Stack:** Python 3.13 standard library and `unittest`.

**Spec:** [Commodity derivative agent design](../specs/2026-11-06-commodity-derivative-agent-design.md), [calculation checks](../../d0/derivative-calculation-checks.md), and the owner's approved next-tool order in the current conversation.

## Global Constraints

- RiskCase is the sole external factual input; no synthetic enterprise/market package or generated pressure path.
- Test only dimensionless identities, accounting balances and invalid-input gates.
- No live valuation, exchange margin inference, historical trading simulation or route enablement.
- Do not batch or recursively delete files or directories.

---

### Task 1: Dated payoff settlement

**Files:** Create `backend/app/derivative/settlement_cashflows.py` and `backend/tests/test_derivative_settlement_cashflows.py`.

**Interface:** Convert an explicit, ordered sequence of code-owned payoff events with observation prefixes, payment dates, position directions, quantities and multipliers into validated `Cashflow` records. A separate explicit premium event is a fixed signed cash flow.

- [ ] Write failing tests for a fixed Asian payoff, interim event timing, short-side sign, premium once, invalid observation and duplicate IDs.
- [ ] Implement and verify focused and full suites.

### Task 2: Named and bucketed Greeks

**Files:** Create `backend/app/derivative/option_greeks.py` and `backend/tests/test_derivative_option_greeks.py`.

**Interface:** Analytic forward Delta, Gamma, Vega and constant-forward/constant-discount expiry decay for Black-76 and Bachelier; a factor-keyed bucket reprice adapter uses the existing finite-difference engine. Reject expiry/zero-volatility kink limits rather than inventing a smooth Greek.

- [ ] Write failing tests against independent Black/Bachelier derivative identities and bucket isolation.
- [ ] Implement and verify focused and full suites.

### Task 3: Supplied multi-date replay

**Files:** Create `backend/app/derivative/historical_replay.py` and `backend/tests/test_derivative_historical_replay.py`.

**Interface:** Consume ordered, sourced observations with observed/published/as-of dates, a code-owned state-transition rule, and dated cash flows. Record daily and cumulative net movement and final enterprise P&L. Reject look-ahead, out-of-order points, future-dated flows and duplicate IDs. Rebalancing remains an explicit caller-owned rule.

- [ ] Write failing tests for a two-step algebraic state transition and each rejection gate.
- [ ] Implement and verify focused and full suites.

### Task 4: Hedge-effect and residual-exposure metrics

**Files:** Create `backend/app/derivative/hedge_effectiveness.py` and `backend/tests/test_derivative_hedge_effectiveness.py`.

**Interface:** Compare aligned unhedged versus hedged enterprise scenario P&L under a frozen extreme set; compute worst-loss reduction and gain surrendered in favourable cases. Separately calculate signed residual quantity by a shared product/period/location bucket; require caller-checked unit compatibility.

- [ ] Write failing tests for protection improvement, upside cost, residual quantity and scenario mismatch.
- [ ] Implement and verify focused and full suites.

### Task 5: Margin/collateral cash-demand adapter

**Files:** Create `backend/app/derivative/margin_cashflows.py` and `backend/tests/test_derivative_margin_cashflows.py`.

**Interface:** Convert a sourced sequence of required collateral balances into dated post/return `LiquidityEvent`s and calculate funding demand using the existing liquidity tool. This does not derive required balances from any exchange or OTC rule.

- [ ] Write failing tests for top-up, return, zero balance, same-date rejection and invalid requirements.
- [ ] Implement, update `docs/d0/commodity-pricing-tools.md`, verify full suite and `git diff --check`.

**Execution note:** `.git/index.lock` is not writable in the current sandbox; leave the worktree changes reviewable if that restriction persists.

**Result (2026-11-10):** All five pure calculation modules and focused mathematical tests were added. The full repository suite now has 204 passing tests, including an extreme positive-ratio Black-76 Greek boundary test. Real RiskCase wiring, live historical replay and formal route enablement remain separate work.
