# Pricing Numerical Methods Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fill the standalone numerical-method tool gaps for quadrature, finite differences and least-squares Monte Carlo under explicitly limited models.

**Architecture:** Each method accepts fully specified mathematical parameters and code-owned payoffs. The implementation cannot select a method, calibrate terms, or mark a catalog route supported. Independent identities and boundary tests precede implementation.

**Tech Stack:** Python 3.13 standard library, `unittest`.

**Spec:** [commodity Derivative design](../specs/2026-11-06-commodity-derivative-agent-design.md) and [pricing tools](../../d0/commodity-pricing-tools.md).

## Global Constraints

- No RiskCase, enterprise, observed market, stress or historical data is generated.
- All product, model and route statuses remain `PLANNED`.
- No untrusted payoff text is evaluated.

## Review Focus

- Numerical integration must state truncation/grid error separately from any market-model error.
- A finite-difference American option cannot price below its matching European option under the same model.
- Least-squares exercise decisions must use information available at each exercise date and retain a reproducible seed.
- Invalid grids, nonfinite payoffs and ill-conditioned regression fail closed.

---

### Task 1: Normal-density quadrature

**Files:** `backend/app/derivative/pricing_quadrature.py`, `backend/tests/test_derivative_quadrature.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** `price_lognormal_quadrature(forward, volatility, expiry, discount_factor, payoff, *, grid_intervals, z_limit) -> float` and `price_normal_quadrature(...) -> float`. Composite Simpson integration uses an explicit standard-normal truncation range and even grid count; payoff receives one terminal level.

- [x] Write constant-payoff, Black 76 cross-check and invalid-grid tests; watch them fail.
- [x] Implement quadrature with finite-domain and numeric checks.
- [x] Run focused and full Derivative tests.

### Task 2: Spot-GBM finite differences

**Files:** `backend/app/derivative/pricing_finite_difference.py`, `backend/tests/test_derivative_finite_difference.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** `price_spot_fd(spot, strike, rate, carry_rate, volatility, expiry, right, exercise_style, *, price_steps, time_steps, log_width) -> float`. A nonnegative-coefficient explicit log-price grid rolls backward with European or American exercise and refuses unstable requested grids.

- [x] Write analytic European comparison, American lower-bound and unstable-grid tests; watch them fail.
- [x] Implement explicit finite difference with boundary and stability checks.
- [x] Run focused and full Derivative tests.

### Task 3: Least-squares Monte Carlo for Bermudan vanilla

**Files:** `backend/app/derivative/pricing_lsmc.py`, `backend/tests/test_derivative_lsmc.py`, `docs/d0/commodity-pricing-tools.md`.

**Interfaces:** `price_bermudan_lsmc(spot, strike, rate, carry_rate, volatility, time_grid, exercise_indices, right, *, paths, seed) -> PathPrice`. Simulate a flat spot-GBM path once, fit a fixed quadratic continuation basis at eligible dates, then evaluate a held-out path sample to avoid in-sample exercise bias. A degenerate or singular basis fails closed unless continuation is exactly deterministic.

- [x] Write zero-volatility limit, European equivalence, American/Bermudan bounds and invalid-schedule tests; watch them fail.
- [x] Implement path split, backward regression and out-of-sample policy evaluation.
- [x] Run focused and full Derivative tests.

### Task 4: Documentation and verification

**Files:** `README.md`, `AGENT.md`, `docs/d0/commodity-pricing-tools.md`.

- [x] Update exact method limitations and test counts without promoting support states.
- [x] Review, run full tests, check catalogs and staged diff, then commit.

**Review record:** A read-only reviewer found three Important issues: the time-zero LSMC exercise decision used the held-out sample, and zero-volatility branches in quadrature and LSMC could return nonfinite prices. Each was reproduced by a failing test and corrected before final verification.

**Verification:** On 2026-11-08, 160 Derivative tests passed across 24 test files. The catalogs retained 19 planned products, 7 planned models, 10 planned numerical methods, and 18 planned routes. No real-input valuation or support promotion occurred.
