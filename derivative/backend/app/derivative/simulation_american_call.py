"""Test-only American call valuation with a separate finite-difference check."""

from __future__ import annotations

import math
from datetime import date, datetime
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .pricing_tree import price_binomial_option
from .pricing_finite_difference import price_spot_fd
from .simulation_candidates import CandidateDecision
from .simulation_assumptions import _digest


@dataclass(frozen=True)
class SimulationOptionValue:
    status: str
    candidate_id: str
    model_price_per_tonne: float | None
    independent_fd_price_per_tonne: float | None
    premium_paid_cny: float | None
    scenario_cashflows: Mapping
    diagnostics: Mapping
    issues: tuple[str, ...]
    input_hash: str


def _quotes(market: Mapping) -> dict:
    return {q['quote_id']: q['fields']['price_or_volatility']['value']
            for s in market['input_bundle']['market_snapshots'] for q in s['quotes']}


def price_american_futures_call(forward: float, strike: float, volatility: float,
                               expiry_years: float, annual_rate: float, *, method: str) -> float:
    """Use the same numerical settings for valuation and risk-factor repricing."""
    if method == 'TREE':
        return price_binomial_option(forward, strike, annual_rate, 0, volatility, expiry_years,
                                     'CALL', 'AMERICAN', steps=300)
    price_steps, time_steps = {'FD': (300, 4000), 'FD_COARSE': (200, 2000)}[method]
    return price_spot_fd(forward, strike, annual_rate, annual_rate, volatility, expiry_years,
                         'CALL', 'AMERICAN', price_steps=price_steps, time_steps=time_steps, log_width=1)


def value_american_call(candidate: CandidateDecision, market: Mapping,
                        scenarios: Sequence[Mapping], *, tolerance_cny_per_tonne: float = 80) -> SimulationOptionValue:
    def stopped(reason):
        return SimulationOptionValue('SUSPENDED', candidate.candidate_id, None, None, None,
                                     {}, {}, (reason,), candidate.input_hash)
    if not candidate.accepted or candidate.product != 'AMERICAN_CALL':
        return stopped('candidate_not_eligible_american_call')
    if _digest(market) != candidate.market_hash:
        return stopped('market_hash_mismatch')
    try:
        terms = candidate.terms
        if terms['exercise_style'] != 'AMERICAN':
            return stopped('exchange_style_mismatch')
        q = _quotes(market)
        underlying = float(q[terms['quote_id']])
        strike = float(terms['strike_cny_per_tonne'])
        sigma = float(q['SYN_OPTION_VOL'])
        option_quotes = {item['quote_id']: item for item in market['simulation_option_quotes']['quotes']}
        oq = option_quotes[terms['premium_quote_id']]
        expiry = (date.fromisoformat(oq['expiry']) -
                  datetime.fromisoformat(market['manifest']['as_of']).date()).days / 365
        if expiry <= 0:
            return stopped('expiry_not_after_as_of')
        rate = -math.log(float(q['SYN_DISCOUNT_FACTOR'])) / expiry
        if sigma < 0 or not 0 < float(q['SYN_DISCOUNT_FACTOR']) <= 1:
            return stopped('invalid_model_input')
        pricing_inputs = {'forward': underlying, 'volatility': sigma, 'expiry_years': expiry,
                          'annual_rate': rate}
        tree, fd_coarse, fd_fine = (price_american_futures_call(**pricing_inputs, strike=strike, method=method)
                                   for method in ('TREE', 'FD_COARSE', 'FD'))
        if max(abs(tree - fd_fine), abs(fd_coarse - fd_fine)) > tolerance_cny_per_tonne:
            return stopped('independent_pricing_check_failed')
        qty = float(terms['quantity_tonnes'])
        if (oq['strike_cny_per_tonne'] != strike or oq['exercise_style'] != 'AMERICAN' or
                oq['contract_month'] != terms['contract_month']):
            return stopped('premium_quote_terms_mismatch')
        premium = float(oq['premium_cny_per_tonne']) * qty
        flows = {}
        for scenario in scenarios:
            end = scenario['future_cny_per_tonne']
            if type(end) not in (int, float) or not math.isfinite(end) or end <= 0:
                return stopped('invalid_scenario_price')
            exercise = end > strike
            # The acquired future is offset at the same settlement: one P&L event.
            future_pnl = qty * (end - strike) if exercise else 0.0
            flows[scenario['scenario_id']] = {
                'exercise': exercise, 'acquired_future_tonnes': qty if exercise else 0,
                'offset_future_tonnes': -qty if exercise else 0,
                'exercise_future_pnl_cny': future_pnl,
                'premium_cashflow_cny': -premium,
                'net_derivative_pnl_cny': future_pnl - premium}
        return SimulationOptionValue('TEST_CHECKED', candidate.candidate_id, tree, fd_fine,
                                     premium, flows,
                                     {'tree_steps': 300, 'fd_coarse_grid': [200, 2000],
                                      'fd_fine_grid': [300, 4000], 'fd_coarse_price': fd_coarse,
                                      'tolerance_cny_per_tonne': tolerance_cny_per_tonne,
                                      'underlying_model': 'lognormal_futures_zero_drift',
                                      'pricing_inputs': pricing_inputs,
                                      'scenario_policy': 'hold_to_expiry_exercise_if_itm_immediate_offset'},
                                     (), candidate.input_hash)
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        return stopped(f'model_input_or_grid_error:{type(error).__name__}')
