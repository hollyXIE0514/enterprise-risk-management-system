"""Simple chooser and compound options under a flat Black 76 forward model.

At the earlier decision date the inner European option is valued from that
date's forward, never from an unseen later path. No term parsing, volatility
calibration, stochastic rates or early-exercise rights are inferred here.
"""

from __future__ import annotations

import math

from .pricing_analytic import _number, _right, price_black76
from .pricing_path import PathPrice, price_lognormal_paths


def _schedule(initial_forward: float, volatility: float, decision_time: float,
              expiry_time: float, discount_decision: float,
              discount_expiry: float, paths: int, seed: int) -> tuple[float, ...]:
    forward = _number("initial forward", initial_forward, positive=True)
    vol = _number("volatility", volatility, nonnegative=True)
    decision = _number("decision time", decision_time, nonnegative=True)
    expiry = _number("expiry time", expiry_time, positive=True)
    first_df = _number("decision discount", discount_decision, positive=True)
    last_df = _number("expiry discount", discount_expiry, positive=True)
    if decision > expiry or type(paths) is not int or paths < 2 or type(seed) is not int:
        raise ValueError("invalid decision schedule or path controls")
    if not math.isfinite(last_df / first_df):
        raise ValueError("relative discount factor is not finite")
    return forward, vol, decision, expiry, first_df, last_df


def price_simple_chooser_black76(
        *, initial_forward: float, strike: float, volatility: float,
        choice_time: float, expiry_time: float, discount_factor_choice: float,
        discount_factor_expiry: float, paths: int, seed: int) -> PathPrice:
    """Holder chooses call or put at choice time; both share strike/expiry."""
    forward, vol, choice, expiry, first_df, last_df = _schedule(
        initial_forward, volatility, choice_time, expiry_time,
        discount_factor_choice, discount_factor_expiry, paths, seed)
    strike = _number("strike", strike, positive=True)
    relative_df = last_df / first_df

    def decision_value(level: float) -> float:
        remaining = expiry - choice
        call = price_black76(level, strike, vol, remaining, relative_df, "CALL")
        put = price_black76(level, strike, vol, remaining, relative_df, "PUT")
        return max(call, put)

    if choice == 0:
        return PathPrice(first_df * decision_value(forward), 0.0, 0, seed)
    return price_lognormal_paths(forward, 0, vol, (0, choice), first_df,
                                 lambda path: decision_value(path[-1]),
                                 paths=paths, seed=seed)


def price_compound_black76(
        *, initial_forward: float, inner_strike: float, outer_strike: float,
        inner_right: str, outer_right: str, volatility: float,
        outer_expiry: float, inner_expiry: float,
        discount_factor_outer: float, discount_factor_inner: float,
        paths: int, seed: int) -> PathPrice:
    """European outer call/put on a European inner call/put value."""
    forward, vol, decision, expiry, first_df, last_df = _schedule(
        initial_forward, volatility, outer_expiry, inner_expiry,
        discount_factor_outer, discount_factor_inner, paths, seed)
    inner_strike = _number("inner strike", inner_strike, positive=True)
    outer_strike = _number("outer strike", outer_strike, nonnegative=True)
    _right(inner_right)
    outer_sign = _right(outer_right)
    relative_df = last_df / first_df

    def decision_value(level: float) -> float:
        inner = price_black76(level, inner_strike, vol, expiry - decision,
                              relative_df, inner_right)
        return max(outer_sign * (inner - outer_strike), 0.0)

    if decision == 0:
        return PathPrice(first_df * decision_value(forward), 0.0, 0, seed)
    return price_lognormal_paths(forward, 0, vol, (0, decision), first_df,
                                 lambda path: decision_value(path[-1]),
                                 paths=paths, seed=seed)
