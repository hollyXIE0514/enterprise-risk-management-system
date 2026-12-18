"""Test-only one-period OTC collar: analytic and independent quadrature prices."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from .pricing_analytic import price_black76
from .pricing_quadrature import price_lognormal_quadrature
from .simulation_assumptions import _digest
from .simulation_candidates import CandidateDecision


@dataclass(frozen=True)
class SimulationCollarValue:
    status: str
    candidate_id: str
    model_price_per_tonne: float | None
    independent_quadrature_price_per_tonne: float | None
    premium_paid_cny: float | None
    scenario_cashflows: Mapping
    diagnostics: Mapping
    issues: tuple[str, ...]
    input_hash: str


def value_collar(candidate: CandidateDecision, market: Mapping,
                 scenarios: Sequence[Mapping], *, tolerance_cny_per_tonne: float = 25) -> SimulationCollarValue:
    def stopped(reason: str) -> SimulationCollarValue:
        return SimulationCollarValue('SUSPENDED', candidate.candidate_id, None, None,
                                     None, {}, {}, (reason,), candidate.input_hash)

    if not candidate.accepted or candidate.product != 'OTC_COLLAR':
        return stopped('candidate_not_eligible_otc_collar')
    if _digest(market) != candidate.market_hash:
        return stopped('market_hash_mismatch')
    try:
        terms = candidate.terms
        addendum = market['simulation_collar_quotes']
        quotes = {q['quote_id']: q for q in addendum['quotes']}
        call = quotes[terms['call_quote_id']]
        put = quotes[terms['put_quote_id']]
        market_quotes = {q['quote_id']: q['fields']['price_or_volatility']['value']
                         for snap in market['input_bundle']['market_snapshots'] for q in snap['quotes']}
        forward = float(market_quotes[terms['quote_id']])
        volatility = float(market_quotes['SYN_OPTION_VOL'])
        discount = float(market_quotes['SYN_DISCOUNT_FACTOR'])
        expiry = (date.fromisoformat(addendum['expiry']) -
                  datetime.fromisoformat(market['manifest']['as_of']).date()).days / 365
        if expiry <= 0 or not 0 <= volatility < 5 or not 0 < discount <= 1:
            return stopped('invalid_model_input')
        call_strike = float(terms['call_strike_cny_per_tonne'])
        put_strike = float(terms['put_strike_cny_per_tonne'])

        def payoff(level: float) -> float:
            return max(level - call_strike, 0) - max(put_strike - level, 0)

        analytic = (price_black76(forward, call_strike, volatility, expiry, discount, 'CALL') -
                    price_black76(forward, put_strike, volatility, expiry, discount, 'PUT'))
        coarse = price_lognormal_quadrature(forward, volatility, expiry, discount, payoff,
                                            grid_intervals=4096, z_limit=8)
        fine = price_lognormal_quadrature(forward, volatility, expiry, discount, payoff,
                                          grid_intervals=8192, z_limit=8)
        if max(abs(analytic - fine), abs(coarse - fine)) > tolerance_cny_per_tonne:
            return stopped('independent_pricing_check_failed')
        qty = float(terms['quantity_tonnes'])
        premium = qty * (float(call['premium_cny_per_tonne']) -
                         float(put['premium_cny_per_tonne']))
        flows = {}
        for scenario in scenarios:
            sid, terminal = scenario['scenario_id'], scenario['future_cny_per_tonne']
            if type(terminal) not in (int, float) or not math.isfinite(terminal) or terminal <= 0:
                return stopped('invalid_scenario_price')
            call_cash = qty * max(terminal - call_strike, 0)
            put_cash = -qty * max(put_strike - terminal, 0)
            flows[sid] = {'long_call_payoff_cny': call_cash,
                          'short_put_payoff_cny': put_cash,
                          'premium_cashflow_cny': -premium,
                          'net_derivative_pnl_cny': call_cash + put_cash - premium}
        return SimulationCollarValue('TEST_CHECKED', candidate.candidate_id, analytic, fine,
                                     premium, flows,
                                     {'model': 'Black76 European call minus put',
                                      'independent_method': 'lognormal Gaussian quadrature',
                                      'quadrature_coarse_price': coarse,
                                      'tolerance_cny_per_tonne': tolerance_cny_per_tonne,
                                      'quote_pair_id': addendum['quote_pair_id'],
                                      'pricing_inputs': {'forward': forward, 'volatility': volatility,
                                                          'expiry_years': expiry,
                                                          'annual_rate': -math.log(discount) / expiry},
                                      'scenario_policy': 'cash_settle_both_legs_at_expiry'},
                                     (), candidate.input_hash)
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        return stopped(f'collar_input_or_pricing_error:{type(error).__name__}')
