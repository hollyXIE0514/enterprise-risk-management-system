"""Terms and valuation-time sensitivities for the selected simulated positions."""

from datetime import date
import math

from .option_greeks import black76_greeks
from .pricing_analytic import price_black76
from .pricing_finite_difference import price_spot_fd
from .pricing_tree import price_binomial_option
from .simulation_batch_greeks import GREEK_LABELS, checked_repricing_metrics
from .simulation_path_options import path_option_mark


def pricing_inputs(params, forward, as_of, expiry):
    days = (date.fromisoformat(expiry) - date.fromisoformat(as_of)).days
    years = days / 365
    rate = params['annual_funding_rate']
    curve = params.get('discount_rate_curve')
    if curve:
        near, far = (curve[key] for key in ('30', '90'))
        if not all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in (near, far)):
            raise ValueError('缺少有效的 SHIBOR 贴现代理曲线')
        weight = min(1.0, max(0.0, (days - 30) / 60))
        rate = math.log1p((near + weight * (far - near)) * days / 360) / years
    return {'forward': forward, 'volatility': params['implied_volatility'],
            'expiry_years': years, 'annual_rate': rate}


def vanilla_mark(factors, right, strike, american):
    forward, vol, years, rate = (factors[key] for key in ('forward', 'volatility', 'expiry_years', 'annual_rate'))
    if american:
        return price_binomial_option(forward, strike, rate, 0, vol, years, right, 'AMERICAN', steps=300)
    return price_black76(forward, strike, vol, years, math.exp(-rate * years), right)


def _option_valuation(offer, terms, factors, quantity):
    right, strike = terms['right'], terms['strike_cny_per_tonne']
    if 'observation_dates' in offer:
        primary = lambda p: path_option_mark(offer, **p).value
        independent = lambda p: path_option_mark(offer, **p, reference=True).value
        model, reference = 'CONDITIONAL_PATH_MONTE_CARLO', 'FULL_PATH_MONTE_CARLO'
    elif offer['exercise_style'] == 'AMERICAN':
        primary = lambda p: vanilla_mark(p, right, strike, True)

        def independent(p):
            return price_spot_fd(p['forward'], strike, p['annual_rate'], p['annual_rate'], p['volatility'],
                                 p['expiry_years'], right, 'AMERICAN', price_steps=300, time_steps=4000, log_width=1)

        model, reference = 'AMERICAN_FUTURES_TREE_300_STEPS', 'FUTURES_FINITE_DIFFERENCE'
    else:
        forward, sigma, years, rate = (factors[key] for key in ('forward', 'volatility', 'expiry_years', 'annual_rate'))
        value = vanilla_mark(factors, right, strike, False)
        if sigma <= 0:
            return value, 'BLACK76', _unavailable('零波动率下的解析敏感度停估')
        g = black76_greeks(forward, strike, sigma, years, math.exp(-rate * years), right)
        values = {'delta': g.delta, 'gamma': g.gamma * 1000, 'vega': g.vega * .01,
                  'theta': (g.theta + rate * g.price) / 365, 'rho': -.01 * years * g.price}
        return g.price, 'BLACK76', _metrics(values, quantity, 'ANALYTIC')
    price = primary(factors)
    try:
        checked = checked_repricing_metrics(factors, {'model_price_per_tonne': price,
                'independent_price_per_tonne': independent(factors)}, quantity, primary, independent, reference)
    except (ValueError, ArithmeticError) as error:
        return price, model, _unavailable(str(error))
    return price, model, checked['metrics']


def _metrics(values, quantity, status):
    return {name: {'status': status, 'per_tonne': values[name], 'position': values[name] * quantity}
            for name in GREEK_LABELS}


def _unavailable(reason):
    return {name: {'status': 'UNAVAILABLE', 'per_tonne': None, 'position': None, 'issue': reason}
            for name in GREEK_LABELS}


def selected_contract(candidate_id, row, series, case):
    if not row['legs']:
        return {'status': 'NO_NEW_HEDGE', 'candidate_id': candidate_id, 'legs': [],
                'greeks': {'status': 'NOT_APPLICABLE', 'position': {}}}
    params, components = case['quotes'], []
    for offer in row['legs']:
        quantity, series_id = offer['quantity_tonnes'], offer['series']
        factors = pricing_inputs(params, series[series_id]['forward'], case['as_of'], offer['expiry'])
        common = {'product': offer['product'], 'series': series_id, 'offer_id': offer['quote_id'],
                  'venue': offer['venue'], 'contract_month': offer['contract_month'], 'expiry': offer['expiry'],
                  'quantity_tonnes': quantity, 'valuation_inputs': factors}
        if offer['product'] == 'FUTURE':
            sign = offer['direction']
            metrics = _metrics({**dict.fromkeys(GREEK_LABELS, 0.0), 'delta': sign}, quantity, 'ANALYTIC')
            components.append({**common, 'side': 'LONG' if sign > 0 else 'SHORT', 'right': 'FUTURE',
                               'entry_cny_per_tonne': offer['entry_cny_per_tonne'], 'model': 'LINEAR_FUTURE',
                               'premium_per_tonne': 0, 'model_value_per_tonne': 0,
                               'settlement': '逐日盯市，模拟平仓日了结剩余头寸', 'greeks': metrics})
            continue
        details = [{key: offer[key] for key in ('right', 'strike_cny_per_tonne')}]
        premiums = [offer.get('bought_ask', offer['premium'])]
        if 'sold_right' in offer:
            details.append({'right': offer['sold_right'], 'strike_cny_per_tonne': offer['sold_strike']})
            premiums.append(-offer['sold_bid'])
        for index, (terms, premium) in enumerate(zip(details, premiums, strict=True)):
            sign = -1 if index else 1
            price, model, metrics = _option_valuation(offer, terms, factors, sign * quantity)
            metrics = {name: {**metric, 'per_tonne': sign * metric['per_tonne'] if metric['per_tonne'] is not None else None}
                       for name, metric in metrics.items()}
            observations = {key: offer[key] for key in ('observation_dates', 'barrier_type', 'barrier_cny_per_tonne',
                                                        'touch_rule') if key in offer}
            settlement = ('仿真到期价内行权，所得期货即刻平仓' if offer['venue'] == 'EXCHANGE'
                          else '按模拟观察及条款在到期日现金结算')
            components.append({**common, **terms, **observations, 'side': 'SHORT' if index else 'LONG',
                               'exercise_style': offer['exercise_style'], 'model': model, 'settlement': settlement,
                               'premium_per_tonne': premium, 'model_value_per_tonne': sign * price, 'greeks': metrics})
    position = {}
    for name in GREEK_LABELS:
        values = [leg['greeks'][name]['position'] for leg in components]
        position[name] = {'value': math.fsum(values) if None not in values else None,
                          'unit': GREEK_LABELS[name][2]}
    available = sum(item['value'] is not None for item in position.values())
    return {'status': 'SIMULATED_CONTRACT', 'candidate_id': candidate_id, 'valuation_date': case['as_of'],
            'currency': 'CNY', 'legs': components,
            'net_premium_cny': math.fsum(leg['premium_per_tonne'] * leg['quantity_tonnes'] for leg in components),
            'model_value_cny': math.fsum(leg['model_value_per_tonne'] * leg['quantity_tonnes'] for leg in components),
            'fees_cny': math.fsum(leg['quantity_tonnes'] * params['round_trip_fee_cny_per_tonne_per_leg']
                                  for leg in components),
            'greeks': {'status': 'COMPLETE' if available == len(position) else 'PARTIAL' if available else 'SUSPENDED',
                       'scope': 'NEW_DERIVATIVE_POSITION_PARALLEL_BUMPS', 'position': position}}
