"""Valuation-time sensitivities of the selected synthetic derivative position."""

from __future__ import annotations

import math
from collections.abc import Mapping

from .option_greeks import black76_greeks
from .sensitivities import finite_difference
from .simulation_american_call import price_american_futures_call
from .simulation_path_options import PATH_OPTION_PRODUCTS, path_option_mark


GREEK_LABELS = {
    'delta': ('Delta（价格敏感度）', '期货等值吨数 / 每吨合约', '期货等值吨'),
    'gamma': ('Gamma（标的涨 1,000 元/吨）', 'Delta 变化 / 每吨合约', '期货等值吨变化'),
    'vega': ('Vega（波动率上升 1 个百分点）', '元/吨', '元'),
    'theta': ('Theta（时间前进 1 个自然日）', '元/吨', '元'),
    'rho': ('Rho（年化贴现率上升 1 个百分点）', '元/吨', '元'),
}
GREEK_STATUS_LABELS = {'CHECKED': '已交叉复核', 'ANALYTIC': '解析计算',
                       'NOT_APPLICABLE': '不适用', 'UNSTABLE': '复核未通过',
                       'UNAVAILABLE': '无法计算'}


def _metric(status, value, quantity, **details):
    return {'status': status, 'per_tonne': value, 'position': value * quantity if value is not None else None,
            **details}


def _american_metrics(contract, inputs, pricing, quantity):
    if inputs['volatility'] <= 0:
        raise ValueError('零波动的退化估值无法稳定计算希腊字母')
    method = {'AMERICAN_LOGNORMAL_TREE': 'TREE', 'AMERICAN_LOGNORMAL_FD': 'FD'}[contract['pricing_model_id']]
    reference_method = 'FD' if method == 'TREE' else 'TREE'
    strike = contract['strike_cny_per_tonne']
    def reprice(factors: Mapping, route: str) -> float:
        return price_american_futures_call(**factors, strike=strike, method=route)

    return checked_repricing_metrics(inputs, pricing, quantity, lambda p: reprice(p, method),
                           lambda p: reprice(p, reference_method), reference_method)


def _path_metrics(contract, inputs, pricing, quantity):
    if inputs['volatility'] <= 0:
        raise ValueError('零波动的路径估值无法稳定计算希腊字母')
    return checked_repricing_metrics(inputs, pricing, quantity,
                           lambda p: path_option_mark(contract, **p).value,
                           lambda p: path_option_mark(contract, **p, reference=True).value,
                           'FULL_PATH_MONTE_CARLO')


def checked_repricing_metrics(inputs, pricing, quantity, primary_price, reference_price, reference_method):
    bumps = {'forward': inputs['forward'] * .03, 'volatility': min(.005, inputs['volatility'] / 2),
             'expiry_years': min(1 / 365, inputs['expiry_years'] / 2), 'annual_rate': .001}
    # Gamma reports the local Delta change per +1,000 CNY/t. Vega/Rho
    # report per percentage point, and Theta is calendar decay at flat rate.
    specifications = {
        'forward': (('delta', 'first', 1, .005), ('gamma', 'second', 1000, .005)),
        'volatility': (('vega', 'first', .01, 2.0),),
        'expiry_years': (('theta', 'first', -1 / 365, .35),),
        'annual_rate': (('rho', 'first', .01, .50),),
    }
    metrics = {}
    for factor, measures in specifications.items():
        try:
            primary = finite_difference(primary_price, inputs, factor, bumps[factor])
            reference = finite_difference(reference_price, inputs, factor, bumps[factor])
            if not (math.isclose(primary.base_value, pricing['model_price_per_tonne'], abs_tol=1e-7)
                    and math.isclose(reference.base_value, pricing['independent_price_per_tonne'], abs_tol=1e-7)):
                raise ValueError('重估基准与已核验期权估值不一致')
        except (ValueError, ArithmeticError) as error:
            for key, *_ in measures:
                metrics[key] = _metric('UNAVAILABLE', None, quantity, issue=str(error))
            continue

        for key, derivative, scale, absolute_floor in measures:
            estimate = scale * getattr(primary, derivative)
            independent = scale * getattr(reference, derivative)
            error_attr = 'refinement_error' if derivative == 'first' else 'second_refinement_error'
            refinement = abs(scale) * getattr(primary, error_attr)
            reference_refinement = abs(scale) * getattr(reference, error_attr)
            difference = abs(estimate - independent)
            limit = max(absolute_floor, .20 * max(abs(estimate), abs(independent)))
            verified = max(refinement, reference_refinement, difference) <= limit
            metrics[key] = _metric('CHECKED' if verified else 'UNSTABLE',
                                   estimate if verified else None, quantity, factor=factor,
                                   reference_per_tonne=independent,
                                   primary_estimate_per_tonne=estimate,
                                   half_step_error=refinement, reference_half_step_error=reference_refinement,
                                   cross_method_difference=difference, tolerance=limit)
    return {'method': 'CENTRAL_REPRICE', 'reference_method': reference_method,
            'bump_by_factor': bumps, 'metrics': metrics}


def _collar_metrics(contract, inputs, price, quantity):
    forward, volatility, expiry, rate = (inputs[k] for k in ('forward', 'volatility', 'expiry_years', 'annual_rate'))
    discount = math.exp(-rate * expiry)
    legs = []
    totals = dict.fromkeys(GREEK_LABELS, 0.0)
    net_price = 0.0
    for leg in contract['legs']:
        greek = black76_greeks(forward, leg['strike_cny_per_tonne'], volatility, expiry, discount, leg['right'])
        sign = 1 if leg['position_side'] == 'LONG' else -1
        values = {'delta': greek.delta, 'gamma': greek.gamma * 1000, 'vega': greek.vega * .01,
                  'theta': (greek.theta + rate * greek.price) / 365, 'rho': -.01 * expiry * greek.price}
        signed = {key: sign * value for key, value in values.items()}
        for key in totals:
            totals[key] += signed[key]
        legs.append({'right': leg['right'], 'side': leg['position_side'],
                     'strike_cny_per_tonne': leg['strike_cny_per_tonne'], 'per_tonne': signed,
                     'position': {key: value * quantity for key, value in signed.items()}})
        net_price += sign * greek.price
    if not math.isclose(net_price, price, abs_tol=1e-7):
        raise ValueError('领口希腊字母的基准净价与合约理论价不一致')
    return {'method': 'BLACK76_ANALYTIC_SIGNED_LEGS', 'legs': legs,
            'metrics': {key: _metric('ANALYTIC', value, quantity) for key, value in totals.items()}}


def selected_position_greeks(contract, valuation, pricing):
    """Calculate model-value sensitivities for the new derivative only."""
    product, quantity = contract['product'], contract['quantity_tonnes']
    inputs = valuation['diagnostics']['pricing_inputs'] if valuation else {'forward': pricing['entry_price_per_tonne']}
    result = {'pricing_model_id': contract['pricing_model_id'], 'quantity_tonnes': quantity,
              'base_price_cny_per_tonne': pricing['model_price_per_tonne'], 'pricing_inputs': inputs,
              'scope': 'NEW_DERIVATIVE_POSITION', 'currency': 'CNY',
              'units': {key: {'per_tonne': unit, 'position': position_unit}
                        for key, (_, unit, position_unit) in GREEK_LABELS.items()},
              'reporting_scales': {'delta': 1, 'gamma': 1000, 'vega': .01, 'theta': -1 / 365, 'rho': .01},
              'theta_basis': 'ACT_365_FLAT_ANNUAL_RATE_WITH_FORWARD_AND_VOLATILITY_HELD_FIXED'}
    if product == 'FUTURE':
        metrics = {key: _metric('NOT_APPLICABLE', None, quantity) for key in GREEK_LABELS}
        metrics['delta'] = _metric('ANALYTIC', 1.0, quantity)
        return {**result, 'status': 'COMPLETE', 'method': 'LINEAR_FUTURE', 'metrics': metrics}
    try:
        if product == 'OTC_COLLAR':
            calculation = _collar_metrics(contract, inputs, pricing['model_price_per_tonne'], quantity)
        elif product in PATH_OPTION_PRODUCTS:
            calculation = _path_metrics(contract, inputs, pricing, quantity)
        else:
            calculation = _american_metrics(contract, inputs, pricing, quantity)
    except (ValueError, ArithmeticError) as error:
        return {**result, 'status': 'SUSPENDED', 'metrics': {}, 'issue': str(error)}
    available = sum(row['position'] is not None for row in calculation['metrics'].values())
    status = 'COMPLETE' if available == len(GREEK_LABELS) else 'PARTIAL' if available else 'SUSPENDED'
    return {**result, **calculation, 'status': status}
