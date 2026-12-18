"""Daily valuation and cash-flow replay for a selected synthetic batch."""

from __future__ import annotations

import math
from dataclasses import asdict
from datetime import date, datetime
from functools import cache

from .cashflow_ledger import Cashflow
from .historical_replay import HistoricalObservation, ReplayTransition, replay_history
from .pricing_analytic import price_black76
from .simulation_american_call import price_american_futures_call
from .simulation_evaluation import batch_cashflow_components
from .simulation_path_options import PATH_OPTION_PRODUCTS, REPLAY_PATHS, path_option_mark, path_option_state


REPLAY_SCENARIO_NAMES = {'BASE': '持平', 'UP': '上涨', 'DOWN': '下跌',
                         'UP_NO_TOUCH': '温和上涨未触上障碍', 'UP_TOUCH_RETRACE': '触上障碍后回落'}


def replay_selected_batch(result: dict, *, progress=None) -> dict:
    contract = result['contract']
    product = contract['product']
    start = datetime.fromisoformat(result['as_of']).date()
    close = date.fromisoformat(contract['close_date'])
    valuation = result['valuation']
    model_inputs = valuation['diagnostics']['pricing_inputs'] if valuation else {}
    model_id = contract['pricing_model_id']
    entry = (model_inputs['forward'] if valuation else result['pricing']['entry_price_per_tonne'])
    if product == 'FUTURE':
        mark_basis = 'FUTURES_DAILY_VARIATION_BEFORE_SETTLEMENT'
        margin_rate = next(q['fields']['price_or_volatility']['value'] for snap in result['market_inputs']
                           for q in snap['quotes'] if q['quote_id'] == 'SYN_MARGIN_RATE')
        initial_collateral = contract['quantity_tonnes'] * entry * margin_rate
    else:
        mark_basis = 'OPTION_THEORETICAL_VALUE_BEFORE_SETTLEMENT'
        initial_collateral = (contract['quantity_tonnes'] * contract['collateral_rule']['initial_cny_per_tonne']
                              if product == 'OTC_COLLAR' else 0.0)

    @cache
    def option_mark(price: float, day: date, known: tuple) -> float:
        remaining = (close - day).days / 365
        volatility, rate = model_inputs['volatility'], model_inputs['annual_rate']
        if product == 'AMERICAN_CALL':
            method = {'AMERICAN_LOGNORMAL_TREE': 'TREE', 'AMERICAN_LOGNORMAL_FD': 'FD'}[model_id]
            return price_american_futures_call(price, contract['strike_cny_per_tonne'], volatility,
                                               remaining, rate, method=method)
        if product in PATH_OPTION_PRODUCTS:
            return path_option_mark(contract, price, volatility, remaining, rate, known=known,
                                    paths=REPLAY_PATHS if day != start else None).value
        discount = math.exp(-rate * remaining)
        return (price_black76(price, contract['call_strike_cny_per_tonne'], volatility, remaining, discount, 'CALL')
                - price_black76(price, contract['put_strike_cny_per_tonne'], volatility, remaining, discount, 'PUT'))

    scenarios = {}
    for scenario in result['scenario_inputs']:
        sid = scenario['scenario_id']
        label = REPLAY_SCENARIO_NAMES[sid]
        if progress:
            progress(f'{label}路径 · 开始逐日重估')
        try:
            scenarios[sid] = _replay_scenario(result, scenario, start, close, entry, initial_collateral,
                                              option_mark, progress)
        except (ValueError, ArithmeticError) as error:
            scenarios[sid] = {'status': 'SUSPENDED', 'issue': str(error)}

    completed = sum(row['status'] == 'COMPLETE' for row in scenarios.values())
    status = 'COMPLETE' if completed == len(scenarios) else 'PARTIAL' if completed else 'SUSPENDED'
    return {'status': status, 'classification': 'SYNTHETIC_TEST_ONLY', 'pricing_model_id': model_id,
            'input_hash': result['input_hash'], 'scenario_set_hash': result['scenario_set_hash'],
            'scenario_basis': result['scenario_basis'], 'start_date': start.isoformat(),
            'close_date': close.isoformat(), 'currency': 'CNY', 'mark_basis': mark_basis,
            'model_inputs_at_entry': model_inputs,
            **({'replay_paths_per_mark': REPLAY_PATHS, 'observation_dates': contract['observation_dates']}
               if product in PATH_OPTION_PRODUCTS else {}),
            'valuation_policy': 'FIXED_ANNUAL_VOLATILITY_AND_RATE_ACT_365' if valuation else 'DAILY_VARIATION',
            'cashflow_policy': {'premium_and_fees': 'ENTRY', 'funding_and_business': 'FIXING',
                                'option_exercise_or_cash_settlement': 'FIXING_ONLY',
                                'liquidity': 'INCLUDES_FULL_PERIOD_FUNDING_RESERVE'},
            'scenarios': scenarios}


def _replay_scenario(result, scenario, start, close, entry, initial_collateral, option_mark, progress):
    contract = result['contract']
    sid, product = scenario['scenario_id'], contract['product']
    expected = result['scenarios'][sid]
    quantity = contract['quantity_tonnes']
    premium, fee = contract['premium_paid_cny'], contract['fee_cny']
    funding = expected['funding_cost_cny']
    points = {start: entry}
    previous = None
    for row in scenario['exercise_price_path']:
        day, value = date.fromisoformat(row['date']), row['future_cny_per_tonne']
        if (not start <= day <= close or (previous is not None and day <= previous)
                or (day == start and value != entry)):
            raise ValueError('回放日期或建仓价格与合约口径不一致')
        points[day] = value
        previous = day
    if close not in points or points[close] != scenario['future_cny_per_tonne']:
        raise ValueError('回放缺少与情景一致的点价日价格')

    observations = tuple(HistoricalObservation(day, day, day, {'forward': price})
                         for day, price in points.items())
    cash_inputs = result['cashflow_inputs']
    inventory = result['batch']['inventory_consumed_tonnes'] * cash_inputs['inventory_book_cost_per_tonne']
    baseline_categories = {'BUSINESS', 'EXISTING_PROTECTION'}
    is_future = product == 'FUTURE'
    observation_dates = frozenset(contract.get('observation_dates', ()))
    observed = {}
    daily = []

    def step(state, factors, day):
        price = factors['forward']
        if day.isoformat() in observation_dates:
            observed[day.isoformat()] = price
        mark = quantity * ((price - state['previous_forward']) if is_future
                           else option_mark(price, day, tuple(observed.values())))
        # Futures cash-settle every valuation day's variation. Options remain open until fixing.
        derivative_settlement = mark if is_future or day == close else 0.0
        costs_and_margin = premium + fee + funding
        collateral = initial_collateral
        if product == 'OTC_COLLAR':
            collateral = max(collateral, quantity * max(contract['put_strike_cny_per_tonne'] - price, 0.0))
        liquidity = costs_and_margin + collateral
        if is_future:
            liquidity += max(0.0, quantity * (entry - price))

        flows = []

        def record(name, category, amount, source):
            flows.append(Cashflow(f'{sid}:{day}:{name}', source, day, 'CNY', category, amount))

        offer_id, batch_id = contract['offer_id'], contract['batch_id']
        if day == start:
            record('premium', 'PREMIUM', -premium, offer_id)
            record('fee', 'FEE', -fee, offer_id)
        if (is_future and day != start) or day == close:
            record('settlement', 'NEW_STRATEGY', derivative_settlement, offer_id)
        if day == close:
            record('funding', 'FUNDING', -funding, offer_id)
            components = batch_cashflow_components(result['assumptions'], price, entry,
                cash_inputs['fixed_purchase_price'], cash_inputs['sale_base_price'], inventory)
            for name, amount in components.items():
                category = 'EXISTING_PROTECTION' if name == 'existing_protection' else 'BUSINESS'
                record(name, category, amount, batch_id)

        cash_without = math.fsum(flow.amount for flow in flows if flow.category in baseline_categories)
        daily.append({'date': day.isoformat(), 'future_cny_per_tonne': price,
                      'position_mark_before_settlement_cny': mark,
                      'derivative_settlement_cny': derivative_settlement,
                      'collateral_before_close_cny': collateral,
                      'collateral_after_close_cny': 0.0 if day == close else collateral,
                      'liquidity_required_cny': liquidity, 'cashflow_without_new_cny': cash_without,
                      'cumulative_without_new_cny': state['baseline_cash'] + cash_without})
        if observation_dates:
            daily[-1]['path_state'] = path_option_state(contract, observed)
        if progress and len(daily) % 25 == 0 and day != close:
            progress(f'{REPLAY_SCENARIO_NAMES[sid]}路径 · 已重估 {len(daily)}/{len(points)} 个观测点')
        return ReplayTransition({'previous_forward': price, 'baseline_cash': daily[-1]['cumulative_without_new_cny']},
                                tuple(flows))

    played = replay_history(observations, {'previous_forward': entry, 'baseline_cash': 0.0}, step)
    for row, ledger in zip(daily, played.days, strict=True):
        row.update(cashflow_with_new_cny=ledger.net_cashflow,
                   cumulative_with_new_cny=ledger.cumulative_cashflow)
    peak = max(daily, key=lambda row: row['liquidity_required_cny'])
    pnl = played.enterprise_pnl
    gross = pnl.category_totals['NEW_STRATEGY']
    checks = [(pnl.baseline_net, expected['baseline_cashflow_cny']),
              (pnl.adopted_net, expected['enterprise_cashflow_cny']),
              (pnl.incremental_change, expected['cashflow_improvement_cny']),
              (gross, expected['gross_option_payoff_cny']),
              (peak['liquidity_required_cny'], expected['peak_liquidity_cny'])]
    if product != 'FUTURE':
        checks.append((daily[0]['position_mark_before_settlement_cny'],
                       quantity * result['pricing']['model_price_per_tonne']))
    if any(not math.isclose(actual, reference, rel_tol=0.0, abs_tol=.01) for actual, reference in checks):
        raise ValueError('逐日估值、资金峰值或期末结算与原计算对账不符')
    min_mark = min(row['position_mark_before_settlement_cny'] for row in daily)
    max_mark = max(row['position_mark_before_settlement_cny'] for row in daily)
    return {'status': 'COMPLETE', 'reconciliation': 'PASSED', 'days': daily,
            'cashflows': [{**asdict(flow), 'payment_date': flow.payment_date.isoformat()}
                          for flow in played.cashflows],
            'min_position_mark_cny': min_mark, 'max_position_mark_cny': max_mark,
            'peak_liquidity_cny': peak['liquidity_required_cny'], 'peak_liquidity_date': peak['date'],
            'gross_derivative_settlement_cny': gross, 'terminal_without_new_cny': pnl.baseline_net,
            'terminal_with_new_cny': pnl.adopted_net, 'net_improvement_cny': pnl.incremental_change}
