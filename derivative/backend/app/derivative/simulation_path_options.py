"""Single-leg synthetic OTC options on explicit discrete observations."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from statistics import NormalDist

from .pricing_analytic import price_black76
from .pricing_path import BarrierPayoff, FixedAsianPayoff, PathPrice, price_lognormal_paths
from .simulation_assumptions import synthetic_future_quote_fields, _digest


ASIAN_PRODUCTS = frozenset({'OTC_ASIAN_CALL', 'OTC_ASIAN_PUT'})
BARRIER_PRODUCTS = frozenset({'OTC_BARRIER_CALL', 'OTC_BARRIER_PUT'})
PATH_OPTION_PRODUCTS = ASIAN_PRODUCTS | BARRIER_PRODUCTS
PATH_MODEL = 'LOGNORMAL_CONDITIONAL_PATH'
PRIMARY_PATHS, REFERENCE_PATHS, REPLAY_PATHS = 4096, 12288, 1024
PRIMARY_SEED, REFERENCE_SEED = 2207, 4603


@dataclass(frozen=True)
class SimulationPathOptionValue:
    status: str
    candidate_id: str
    model_price_per_tonne: float | None
    independent_path_price_per_tonne: float | None
    premium_paid_cny: float | None
    scenario_cashflows: Mapping
    diagnostics: Mapping
    issues: tuple[str, ...]
    input_hash: str


def path_quote_terms(quote: Mapping) -> dict:
    terms = {'direction': 'LONG', 'quote_id': quote['underlying_quote_id'],
             'contract_month': quote['contract_month'], 'exercise_style': 'EUROPEAN',
             'premium_quote_id': quote['quote_id'], 'right': quote['right'],
             'expiry': quote['expiry'], 'strike_cny_per_tonne': quote['strike_cny_per_tonne'],
             'observation_dates': quote['observation_dates']}
    other_fields = ('average_type',) if quote['product'] in ASIAN_PRODUCTS else (
        'barrier_type', 'barrier_cny_per_tonne', 'touch_rule')
    return {**terms, **{key: quote[key] for key in other_fields}}


def path_quote_issue(market: Mapping, quote: Mapping) -> str | None:
    addendum = market.get('simulation_path_option_quotes', {})
    batch = market.get('batch_example', {}).get('batch', {})
    permission = addendum.get('source_and_permission', {})
    product = quote.get('product')
    listed_month = synthetic_future_quote_fields(market).get('delivery_period', {}).get('value')
    if (product not in PATH_OPTION_PRODUCTS or quote.get('right') != product.rsplit('_', 1)[-1]
            or addendum.get('classification') != 'SYNTHETIC_TEST_ONLY' or addendum.get('version') != '1'
            or addendum.get('as_of') != market['manifest']['as_of']
            or addendum.get('currency') != 'CNY' or addendum.get('price_unit') != 'CNY/tonne'
            or addendum.get('venue_type') != 'OTC'
            or not isinstance(permission, Mapping) or permission.get('source_class') != 'SELF_GENERATED_TEST'
            or not permission.get('source_id') or any(permission.get(use) is not True for use in
                                                       ('internal_calculation', 'external_model_transfer', 'display'))
            or quote.get('source_status') != 'SYNTHETIC_TEST_ONLY'
            or quote.get('exercise_style') != 'EUROPEAN' or quote.get('side') != 'ASK'
            or quote.get('settlement_rule') != 'CASH_AT_EXPIRY'
            or not listed_month or quote.get('contract_month') != listed_month
            or quote.get('underlying_quote_id') != batch.get('underlying_quote_id')
            or quote.get('expiry') != batch.get('pricing_date')
            or not isinstance(quote.get('quote_id'), str) or not quote['quote_id']):
        return '缺少与该批点价、标的或权限匹配的场外报价'
    positive = ('strike_cny_per_tonne', 'premium_cny_per_tonne')
    if product in BARRIER_PRODUCTS:
        positive += ('barrier_cny_per_tonne',)
        if (quote.get('barrier_type') not in ('UP_IN', 'UP_OUT', 'DOWN_IN', 'DOWN_OUT')
                or quote.get('touch_rule') not in ('AT_OR_BEYOND', 'STRICT_BEYOND')):
            return '障碍类型或触碰规则无效'
    elif quote.get('average_type') != 'ARITHMETIC_EQUAL':
        return '均价计算规则无效'
    fee, capacity = quote.get('option_fee_cny_per_lot'), quote.get('quoted_quantity_tonnes')
    if (any(type(quote.get(key)) not in (int, float) or not math.isfinite(quote[key]) or quote[key] <= 0
            for key in positive) or type(fee) not in (int, float) or not math.isfinite(fee) or fee < 0
            or type(capacity) is not int or capacity <= 0):
        return '执行价、权利金、手续费或报价容量无效'
    dates = quote.get('observation_dates')
    try:
        start = datetime.fromisoformat(addendum['as_of']).date()
        parsed = [date.fromisoformat(day) for day in dates] if isinstance(dates, list) else []
    except (TypeError, ValueError):
        return '场外报价观察日格式无效'
    minimum = 2 if product in ASIAN_PRODUCTS else 1
    if (len(parsed) < minimum or parsed != sorted(set(parsed)) or parsed[0] <= start
            or parsed[-1].isoformat() != quote['expiry'] or [day.isoformat() for day in parsed] != dates
            or any(not set(dates) <= {row['date'] for row in scenario['exercise_price_path']}
                   for scenario in market['scenario_set']['scenarios'])):
        return '场外报价观察日缺失、无序或与情景路径不一致'
    return None


def _payoff(terms: Mapping):
    indices = tuple(range(len(terms['observation_dates'])))
    strike = terms['strike_cny_per_tonne']
    if terms['product'] in ASIAN_PRODUCTS:
        return FixedAsianPayoff(terms['right'], strike, indices)
    return BarrierPayoff(terms['right'], strike, terms['barrier_type'], terms['barrier_cny_per_tonne'],
                         indices, terms['touch_rule'] == 'AT_OR_BEYOND', 0)


def _touched(terms: Mapping, levels: tuple) -> bool:
    barrier, inclusive = terms['barrier_cny_per_tonne'], terms['touch_rule'] == 'AT_OR_BEYOND'
    if terms['barrier_type'].startswith('UP'):
        return any(level >= barrier if inclusive else level > barrier for level in levels)
    return any(level <= barrier if inclusive else level < barrier for level in levels)


def path_option_state(terms: Mapping, observations: Mapping) -> dict:
    dates = terms['observation_dates']
    levels = tuple(observations[day] for day in dates if day in observations)
    complete = len(levels) == len(dates)
    state = {'observation_count': len(levels),
             'payoff_cny_per_tonne': _payoff(terms)(levels) if complete else None}
    if terms['product'] in ASIAN_PRODUCTS:
        state['observed_average_cny_per_tonne'] = math.fsum(levels) / len(levels) if levels else None
    else:
        hit = _touched(terms, levels)
        state.update(barrier_hit=hit, active_at_expiry=(hit == terms['barrier_type'].endswith('IN'))
                     if complete else None)
    return state


def _conditional_payoff(terms, known, forward, volatility, dt, full_payoff):
    """Integrate the final fixing under the lognormal model before averaging earlier paths."""
    if volatility == 0:
        return full_payoff(known + (forward,))
    strike, right = terms['strike_cny_per_tonne'], terms['right']
    if terms['product'] in ASIAN_PRODUCTS:
        n = len(terms['observation_dates'])
        last_strike = n * strike - math.fsum(known)
        if last_strike <= 0:
            return (forward - last_strike) / n if right == 'CALL' else 0.0
        return price_black76(forward, last_strike, volatility, dt, 1, right) / n

    barrier, kind = terms['barrier_cny_per_tonne'], terms['barrier_type']
    vanilla = price_black76(forward, strike, volatility, dt, 1, right)
    if _touched(terms, known):
        return vanilla if kind.endswith('IN') else 0.0
    scale = volatility * math.sqrt(dt)
    if right == 'CALL' and barrier > strike:
        delta_cash = (barrier - strike) * NormalDist().cdf(math.log(forward / barrier) / scale - scale / 2)
        upper = price_black76(forward, barrier, volatility, dt, 1, 'CALL') + delta_cash
    elif right == 'CALL':
        upper = vanilla
    elif barrier < strike:
        delta_cash = (strike - barrier) * NormalDist().cdf(-math.log(forward / barrier) / scale + scale / 2)
        upper = vanilla - price_black76(forward, barrier, volatility, dt, 1, 'PUT') - delta_cash
    else:
        upper = 0.0
    upper = min(vanilla, max(0.0, upper))
    return upper if kind in ('UP_IN', 'DOWN_OUT') else vanilla - upper


def path_option_mark(terms, forward, volatility, expiry_years, annual_rate, *, known=(),
                     paths=None, reference=False) -> PathPrice:
    payoff = _payoff(terms)
    dates = terms['observation_dates']
    if len(known) == len(dates):
        return PathPrice(payoff(known), 0.0, 0, 0)
    expiry = date.fromisoformat(terms['expiry'])
    times = (0.0,) + tuple(expiry_years - (expiry - date.fromisoformat(day)).days / 365
                           for day in dates[len(known):])
    if any(left >= right for left, right in zip(times, times[1:])):
        raise ValueError('未定盘观察日必须晚于估值时点')
    discount = math.exp(-annual_rate * expiry_years)
    if reference:
        return price_lognormal_paths(forward, 0, volatility, times, discount,
            lambda path: payoff(known + path[1:]), paths=paths or REFERENCE_PATHS, seed=REFERENCE_SEED)

    def conditioned(path):
        return _conditional_payoff(terms, known + path[1:], path[-1], volatility,
                                   times[-1] - times[-2], payoff)

    if len(times) == 2:
        return PathPrice(discount * conditioned((forward,)), 0.0, 0, PRIMARY_SEED)
    return price_lognormal_paths(forward, 0, volatility, times[:-1], discount, conditioned,
                                 paths=paths or PRIMARY_PATHS, seed=PRIMARY_SEED)


def value_path_option(candidate, market, scenarios) -> SimulationPathOptionValue:
    def suspended(issue):
        return SimulationPathOptionValue('SUSPENDED', candidate.candidate_id, None, None, None,
                                         {}, {}, (issue,), candidate.input_hash)

    if not candidate.accepted or candidate.product not in PATH_OPTION_PRODUCTS or _digest(market) != candidate.market_hash:
        return suspended('场外候选条款或冻结行情不匹配')
    try:
        terms = candidate.terms
        quote = next(row for row in market['simulation_path_option_quotes']['quotes']
                     if row['quote_id'] == terms['premium_quote_id'])
        q = {row['quote_id']: row['fields']['price_or_volatility']['value']
             for snap in market['input_bundle']['market_snapshots'] for row in snap['quotes']}
        start = datetime.fromisoformat(market['manifest']['as_of']).date()
        expiry = (date.fromisoformat(terms['expiry']) - start).days / 365
        inputs = {'forward': q[terms['quote_id']], 'volatility': q['SYN_OPTION_VOL'],
                  'expiry_years': expiry, 'annual_rate': -math.log(q['SYN_DISCOUNT_FACTOR']) / expiry}
        main = path_option_mark(terms, **inputs)
        independent = path_option_mark(terms, **inputs, reference=True)
        tolerance = max(35.0, 4 * math.hypot(main.standard_error, independent.standard_error))
        if (max(main.standard_error, independent.standard_error) > 200
                or abs(main.value - independent.value) > tolerance):
            return suspended('路径估值未通过独立全路径复核或抽样误差过大')
        quantity = terms['quantity_tonnes']
        premium = quote['premium_cny_per_tonne'] * quantity
        flows = {}
        for row in scenarios:
            prices = {point['date']: point['future_cny_per_tonne'] for point in row['exercise_price_path']}
            state = path_option_state(terms, {day: prices[day] for day in terms['observation_dates']})
            if candidate.product in ASIAN_PRODUCTS:
                state['average_minus_procurement_fixing_cny_per_tonne'] = (
                    state['observed_average_cny_per_tonne'] -
                    row.get('enterprise_fixing_cny_per_tonne', row['future_cny_per_tonne']))
            payoff = quantity * state['payoff_cny_per_tonne']
            flows[row['scenario_id']] = {'gross_payoff_cny': payoff,
                'net_derivative_pnl_cny': payoff - premium, 'path_state': state}
        diagnostics = {'pricing_inputs': inputs, 'model': PATH_MODEL, 'tolerance_cny_per_tonne': tolerance,
            'main_standard_error_cny_per_tonne': main.standard_error, 'main_paths': main.paths,
            'main_seed': main.seed, 'reference_standard_error_cny_per_tonne': independent.standard_error,
            'reference_paths': independent.paths, 'reference_seed': independent.seed,
            'replay_paths_per_mark': REPLAY_PATHS}
        return SimulationPathOptionValue('TEST_CHECKED', candidate.candidate_id, main.value, independent.value,
                                         premium, flows, diagnostics, (), candidate.input_hash)
    except (KeyError, ValueError, TypeError, ArithmeticError, StopIteration) as error:
        return suspended(f'场外路径或估值输入无效：{error}')
