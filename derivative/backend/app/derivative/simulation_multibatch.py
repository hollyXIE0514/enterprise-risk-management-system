"""Dated business exposure and portfolio comparison for the versioned synthetic case."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from itertools import product
import json
import math
from operator import add
from random import Random
from statistics import fmean, pstdev

from . import stress_comparison as comparison
from .market_risk_paths import GarchState, sample_aligned_shocks, simulate_garch
from .pricing_model_registry import pricing_routes
from . import pricing_ensemble as pricing
from . import pricing_extensions
from . import model_robustness
from .pricing_validation import market_errors
from .simulation_multibatch_contract import selected_contract
from .simulation_path_options import path_option_state


TEST_ONLY = 'SYNTHETIC_TEST_ONLY'
BASELINE = 'BASELINE'
PRODUCT_NAMES = {
    'FUTURE': '期货', 'AMERICAN_CALL': '场内美式看涨', 'AMERICAN_PUT': '场内美式看跌',
    'LISTED_COLLAR': '场内领口组合', 'OTC_COLLAR': '场外领口',
    'OTC_ASIAN_CALL': '场外亚式看涨', 'OTC_ASIAN_PUT': '场外亚式看跌',
    'OTC_BARRIER_CALL': '场外障碍看涨', 'OTC_BARRIER_PUT': '场外障碍看跌',
}


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _number(value, minimum=0):
    if type(value) not in (int, float) or not math.isfinite(value) or value < minimum:
        raise ValueError('仿真输入存在无效数值')
    return value


def _keyed(rows):
    indexed = {row['id']: row for row in rows}
    if len(indexed) != len(rows) or not indexed or any(not key for key in indexed):
        raise ValueError('仿真输入标识必须非空且唯一')
    return indexed


def _day_grid(as_of, last):
    dates = [as_of + timedelta(days=step) for step in range((last - as_of).days + 1)]
    return [day.isoformat() for day in dates if day.weekday() < 5]


def _fixings(days, indices):
    if (not days or len(days) != len(set(days)) or list(days) != sorted(days)
            or any(day not in indices or indices[day] == 0 for day in days)):
        raise ValueError(f'定价或观察日期必须是建仓后的有效仿真工作日且不得重复：{days}')
    return [indices[day] for day in days]


def _business_legs(business, profile, series, indices):
    spot_ref = business['reference_spot_cny_per_tonne']
    sale_ref = _number(business['sale_reference_cny_per_tonne'], 1)
    batches = _keyed(business['batches'])
    overrides = profile.get('buy_date_overrides', {})
    if not overrides.keys() <= {key for key, row in batches.items() if 'buy_fixing_dates' in row}:
        raise ValueError('采购定价日期替换引用了不存在的待定价采购')
    legs, sold = [], dict.fromkeys(batches, 0)

    def fixed(batch, kind, amount, day):
        if day not in indices:
            raise ValueError(f'固定金额记账日期不在仿真工作日内：{day}')
        legs.append({'batch': batch, 'kind': kind, 'fixed_cny': amount, 'sensitivity_tonnes': 0,
                     'dates': [day], 'reference_cny_per_tonne': 0, 'price_basis': 'FIXED'})

    def linked(batch, kind, dates, exposure, amount, ref, basis='SPOT'):
        _fixings(dates, indices)
        legs.append({'batch': batch, 'kind': kind, 'fixed_cny': amount, 'sensitivity_tonnes': exposure,
                     'dates': dates, 'reference_cny_per_tonne': ref, 'price_basis': basis})

    for key, row in batches.items():
        quantity = _number(row['tonnes'], 1)
        if 'fixed_cost_cny_per_tonne' in row:
            fixed(key, '固定库存成本', -quantity * _number(row['fixed_cost_cny_per_tonne'], 1),
                  row['fixed_cost_date'])
        else:
            basis = row.get('buy_price_basis', 'SPOT')
            if basis != 'SPOT' and basis not in series:
                raise ValueError('采购定价标的缺少匹配的期货月份')
            ref = spot_ref if basis == 'SPOT' else series[basis]['forward']
            linked(key, '浮动采购成本', overrides.get(key, row['buy_fixing_dates']), -quantity,
                   -quantity * ref, ref, basis)
        if 'fixed_sales_cny_per_tonne' in row:
            fixed(key, '已锁价销售', quantity * _number(row['fixed_sales_cny_per_tonne'], 1),
                  row['fixed_sales_date'])
            sold[key] += quantity
    for row in profile['linked_sales']:
        quantity = _number(row['tonnes'], 1)
        link = _number(row['pass_through'])
        if link > 1 or row['batch'] not in batches:
            raise ValueError('销售联动比例或批次引用无效')
        sold[row['batch']] += quantity
        linked(row['batch'], '浮动销售收入', row['dates'], quantity * link, quantity * sale_ref, spot_ref)
    if any(not math.isclose(sold[key], row['tonnes']) for key, row in batches.items()):
        raise ValueError('每个业务批次的销售吨数须与分配的原料当量一致')
    for row in business['existing_futures']:
        if row['direction'] not in {'LONG', 'SHORT'}:
            raise ValueError('已有期货方向无效')
        key = row['series']
        direction = 1 if row['direction'] == 'LONG' else -1
        linked('EXISTING', '已有期货', [series[key]['hedge_end']], direction * _number(row['tonnes'], 1),
               0, _number(row['entry_cny_per_tonne'], 1), key)
    return legs


def _exposure(legs, series):
    ends = [row['hedge_end'] for row in series.values()]
    spot = dict.fromkeys(ends, 0.0)
    futures_business = dict.fromkeys(ends, 0.0)
    existing = dict.fromkeys(ends, 0.0)
    for leg in legs:
        if leg['price_basis'] == 'FIXED':
            continue
        counts = Counter(next(end for end in ends if day <= end) for day in leg['dates'])
        ledger = spot if leg['price_basis'] == 'SPOT' else futures_business
        if leg['kind'] == '已有期货':
            ledger = existing
        for end, count in counts.items():
            ledger[end] += leg['sensitivity_tonnes'] * (count / len(leg['dates']))
    # The combined coefficient assumes parallel 1 CNY/t moves within each window.
    return spot, futures_business, existing, {day: spot[day] + futures_business[day] + existing[day] for day in ends}


def _synthetic_shock_bank(window, count, as_of):
    """Freeze symmetric, standardized spot/futures shock pairs before ranking."""
    rng = Random(window['bank_seed'])
    correlation = _number(window['correlation'])
    if correlation > 1 or type(count) is not int or count < 20 or count % 2:
        raise ValueError('合成冲击库大小或配对参数无效')
    pairs = []
    for _ in range(count // 2):
        common = rng.gauss(0, 1) * (2.4 if rng.random() < 0.08 else 1)
        specific = rng.gauss(0, 1)
        spot = correlation * common + math.sqrt(1 - correlation ** 2) * specific
        pairs.extend(((spot, common), (-spot, -common)))
    spot_sd, future_sd = map(pstdev, zip(*pairs))
    dates = [as_of - timedelta(days=count - offset) for offset in range(count)]
    spot = {day: values[0] / spot_sd for day, values in zip(dates, pairs)}
    future = {day: values[1] / future_sd for day, values in zip(dates, pairs)}
    return spot, future


def _market_paths(case, dates, series):
    market = case['market']
    as_of = date.fromisoformat(case['as_of'])
    spot_start = _number(case['business']['reference_spot_cny_per_tonne'], 1)
    steps = len(dates) - 1

    def prices(spot, future):
        return {'SPOT': spot, **{key: tuple(row['forward'] * factor for factor in future)
                                 for key, row in series.items()}}

    def interpolate(factors, anchors):
        if len(factors) != len(anchors) or factors[0] != 1:
            raise ValueError('压力路径必须在统一起点及两期定价日给定价格因子')
        for factor in factors:
            _number(factor, 1e-6)
        path = [1.0]
        for left, right, start, end in zip(anchors, anchors[1:], factors, factors[1:]):
            path.extend(start + (end - start) * step / (right - left) for step in range(1, right - left + 1))
        return tuple(path)

    anchors = [0, *(dates.index(row['hedge_end']) for row in series.values())]
    stress = {key: prices(tuple(spot_start * value for value in interpolate(row['spot_factors'], anchors)),
                          interpolate(row['futures_factors'], anchors))
              for key, row in _keyed(market['stress']).items()}
    enabled = market.get('garch_enabled', True)
    if type(enabled) is not bool:
        raise ValueError('模型开关须为布尔值')
    if not enabled:
        calibration = case.get('observed_market', {}).get('calibration', {})
        return stress, {}, {'method': None, 'path_counts': {},
                            'status': calibration.get('status', 'DISABLED'),
                            'reason': calibration.get('reason', '本轮关闭随机仿真')}
    if type(market['path_count']) is not int or market['path_count'] < 100:
        raise ValueError('每个模型窗口至少需要 100 条路径')
    windows = {}
    definitions = _keyed(market['windows'])
    if 'DECISION' not in definitions or len(definitions) < 2:
        raise ValueError('补充仿真需要主样本和复测样本')
    observed = case.get('observed_market')
    seed_fields = ('path_seed',) if observed else ('bank_seed', 'path_seed')
    if any(len({window[key] for window in definitions.values()}) != len(definitions) for key in seed_fields):
        raise ValueError('主样本和复测样本须使用不同的种子')
    if observed:
        residuals = observed['calibration']['paired_residuals']
        days = [date.fromisoformat(row['date']) for row in residuals]
        if (observed['snapshot_date'] != case['as_of'] or len(days) < 250
                or days != sorted(set(days)) or days[-1] > as_of):
            raise ValueError('真实残差样本须与估值日匹配、日期唯一且无估值日后的记录')
        spot_bank = dict(zip(days, (row['spot'] for row in residuals)))
        future_bank = dict(zip(days, (row['future'] for row in residuals)))
    for key, window in definitions.items():
        bank_spot, bank_future = ((spot_bank, future_bank) if observed
                                  else _synthetic_shock_bank(window, market['shock_pairs'], as_of))
        samples = sample_aligned_shocks(bank_spot, bank_future, path_count=market['path_count'],
                                        step_count=steps, seed=window['path_seed'])
        scale = _number(window.get('variance_scale', 1.0), 1e-6)
        states = []
        for name in ('spot_garch', 'future_garch'):
            state = market[name]
            states.append(GarchState(**{**state, 'omega': state['omega'] * scale,
                                        'next_variance': state['next_variance'] * scale}))
        spot_state, future_state = states
        paths = []
        for shocks in samples:
            spot, future = zip(*shocks)
            paths.append(prices(simulate_garch(spot_start, spot_state, spot),
                                simulate_garch(1, future_state, future)))
        windows[key] = paths
    model = {'status': 'READY', 'method': 'GARCH_1_1_PAIRED_HISTORICAL_FHS' if observed else 'GARCH_1_1_SYNTHETIC_SHOCK_RESAMPLING',
             'targets': {'spot': observed['spot']['field'] if observed else '合成电池级碳酸锂现货',
                         'futures': observed['future']['field'] if observed else '合成碳酸锂期货价格'},
             'from': dates[0], 'to': dates[-1], 'path_counts': {key: len(paths) for key, paths in windows.items()}}
    if observed:
        model['calibration'] = {'from': observed['calibration']['start'], 'to': observed['calibration']['end'],
                                'paired_residual_count': len(residuals)}
    return stress, windows, model


def _quote_terms(case, series):
    params = case['quotes']
    quotes = {}
    distance = params['collar_otm_cny_per_tonne']
    for key, contract in series.items():
        forward, expiry = contract['forward'], contract['hedge_end']

        def offer(family, direction, venue, **terms):
            quote_id = f'{key}:{family}:{direction}'
            quotes[quote_id] = {'quote_id': quote_id, 'product': family, 'series': key, 'direction': direction,
                                'venue': venue, 'expiry': expiry, 'contract_month': contract['contract_month'],
                                'capacity_tonnes': contract['quote_capacity_tonnes'],
                                'option_fee_legs': 0 if family == 'FUTURE' else 1, **terms}

        for direction, right in ((1, 'CALL'), (-1, 'PUT')):
            offer('FUTURE', direction, 'EXCHANGE', entry_cny_per_tonne=forward, premium=0)
            listed_atm = min((_listed_strike(forward, -1), _listed_strike(forward, 1)),
                             key=lambda strike: abs(strike - forward))
            offer(f'AMERICAN_{right}', direction, 'EXCHANGE', right=right, exercise_style='AMERICAN',
                  strike_cny_per_tonne=listed_atm)
            sold = 'PUT' if right == 'CALL' else 'CALL'
            for family, venue in (('LISTED_COLLAR', 'EXCHANGE'), ('OTC_COLLAR', 'OTC')):
                bought_strike = forward + direction * distance
                sold_strike = forward - direction * distance
                if venue == 'EXCHANGE':
                    bought_strike = _listed_strike(bought_strike, direction)
                    sold_strike = _listed_strike(sold_strike, -direction)
                offer(family, direction, venue, right=right, strike_cny_per_tonne=bought_strike,
                      sold_right=sold, sold_strike=sold_strike, option_fee_legs=2,
                      exercise_style='AMERICAN' if venue == 'EXCHANGE' else 'EUROPEAN')
            for style in ('ASIAN', 'BARRIER'):
                family = f'OTC_{style}_{right}'
                terms = {'product': family, 'expiry': expiry, 'right': right, 'strike_cny_per_tonne': forward,
                         'observation_dates': contract['observations']}
                if style == 'BARRIER':
                    terms.update(barrier_type='UP_IN' if direction == 1 else 'DOWN_IN',
                                 barrier_cny_per_tonne=forward + direction * params['barrier_distance_cny_per_tonne'],
                                 touch_rule='AT_OR_BEYOND')
                offer(family, direction, 'OTC',
                      exercise_style='EUROPEAN', **{k: v for k, v in terms.items() if k not in {'expiry', 'product'}})
    return quotes


def _listed_strike(strike, direction):
    grid = 1000 if strike <= 100000 else 2000
    round_out = math.ceil if direction > 0 else math.floor
    return grid * round_out(strike / grid)


@dataclass(frozen=True)
class UnitCash:
    pnl: float
    cost: float
    liquidity: tuple
    gross: float
    premium: float
    fee: float
    funding: float


def _intrinsic(right, price, strike):
    return max(0.0, price - strike if right == 'CALL' else strike - price)


def _unit_cash(offer, path, indices, day_fractions, params):
    end = indices[offer['expiry']]
    all_prices = path[offer['series']]
    prices = all_prices[:end + 1]
    fee = params['round_trip_fee_cny_per_tonne_per_leg'] * max(1, offer['option_fee_legs'])
    upfront = offer['premium'] + fee
    family = offer['product']
    if family == 'FUTURE':
        direction, entry = offer['direction'], offer['entry_cny_per_tonne']
        gross = direction * (prices[-1] - entry)
        reserves = [params['margin_rate'] * price + max(0, direction * (entry - price)) for price in prices]
    elif 'observation_dates' in offer:
        observations = {day: prices[indices[day]] for day in offer['observation_dates']}
        gross = path_option_state(offer, observations)['payoff_cny_per_tonne']
        reserves = [0.0] * len(prices)
    else:
        gross = _intrinsic(offer['right'], prices[-1], offer['strike_cny_per_tonne'])
        reserves = [0.0] * len(prices)
        if 'sold_right' in offer:
            short_payoffs = [_intrinsic(offer['sold_right'], price, offer['sold_strike']) for price in prices]
            gross -= short_payoffs[-1]
            if offer['venue'] == 'OTC':
                initial = params['otc_initial_collateral_rate'] * prices[0]
                reserves = [max(initial, amount) for amount in short_payoffs]
            else:
                reserves = [params['margin_rate'] * price + amount for price, amount in zip(prices, short_payoffs)]
    funding = params['annual_funding_rate'] * sum(max(0, upfront + reserve) * dt
                                                  for reserve, dt in zip(reserves, day_fractions[:end]))
    cost = upfront + funding
    net = gross - cost
    liquidity = tuple(max(0, upfront + reserve) for reserve in reserves[:-1]) + (
        max(0, cost + reserves[-1], -net),) + (max(0, -net),) * (len(all_prices) - len(prices))
    return UnitCash(net, cost, liquidity, gross, offer['premium'], fee, funding)


def _margin(legs, path, indices):
    return math.fsum(leg['fixed_cny'] + leg['sensitivity_tonnes'] * (
        fmean(path[leg['price_basis']][indices[day]] for day in leg['dates']) - leg['reference_cny_per_tonne'])
        if leg['price_basis'] != 'FIXED' else leg['fixed_cny'] for leg in legs)


def _plan_cash(actions, cash):
    if not actions:
        return 0.0, 0.0, 0.0
    if len(actions) == 1:
        key, qty = actions[0]
        unit = cash[key]
        return qty * unit.pnl, qty * unit.cost, qty * max(unit.liquidity)
    (key1, q1), (key2, q2) = actions
    first, second = cash[key1], cash[key2]
    return (q1 * first.pnl + q2 * second.pnl, q1 * first.cost + q2 * second.cost,
            max(map(add, (q1 * x for x in first.liquidity), (q2 * x for x in second.liquidity))))


def _metrics(actions, samples, baseline, policy):
    fills = [_plan_cash(actions, cash) for cash in samples]
    loss = [max(0.0, policy['minimum_contribution_cny'] - unhedged - fill[0])
            for unhedged, fill in zip(baseline, fills)]
    tail_count = math.ceil(len(loss) * policy['tail_fraction'])
    liquidity = sorted(item[2] for item in fills)
    return {'tail_shortfall_cny': fmean(sorted(loss, reverse=True)[:tail_count]),
            'contribution_shortfall_frequency': sum(item > 1e-6 for item in loss) / len(loss),
            'expected_cost_cny': fmean(item[1] for item in fills),
            'p95_liquidity_cny': liquidity[math.ceil(len(liquidity) * 0.95) - 1],
            'liquidity_over_budget_frequency': sum(x > policy['incremental_liquidity_budget_cny']
                                                   for x in liquidity) / len(liquidity)}


def _evaluate_profile(legs, series, quotes, indices, stress, windows, cash_stress, cash_windows, policy, rules, propose=None, recommend=None):
    spot, futures_business, existing, residual = _exposure(legs, series)
    by_window = []
    for key, contract in series.items():
        net = residual[contract['hedge_end']]
        options = [None]
        for quote_id, offer in quotes.items():
            if offer['series'] == key and net * offer['direction'] < 0:
                quantities = comparison.quantities(net, offer['capacity_tonnes'], rules)
                options.extend((quote_id, quantity) for quantity in quantities)
        by_window.append(options)
    plans = {}
    for pair in product(*by_window):
        legs_in_plan = tuple(action for action in pair if action is not None)
        key = '+'.join(f'{quote_id}:{qty}' for quote_id, qty in legs_in_plan) or BASELINE
        plans[key] = legs_in_plan
    stress_base = {key: _margin(legs, path, indices) for key, path in stress.items()}
    def deterministic(actions):
        terms = [{**quotes[qid], 'quantity_tonnes': qty} for qid, qty in actions]
        metrics = {s: _plan_cash(actions, cash) for s, cash in cash_stress.items()}
        return comparison.assess(terms, metrics, stress_base, rules)

    candidates = {key: deterministic(plan) for key, plan in plans.items()}
    decision = comparison.compare(candidates, rules)
    picks = decision['comparison_ids']
    # Freeze eligibility and reference before computing optional simulation diagnostics.
    if 'DECISION' in windows:
        baseline = [_margin(legs,path,indices) for path in windows['DECISION']]
        for key, row in candidates.items():
            row.update(_metrics(plans[key],cash_windows['DECISION'],baseline,policy))
    else:
        for row in candidates.values():
            row.update(tail_shortfall_cny=None, contribution_shortfall_frequency=None, expected_cost_cny=None,
                       p95_liquidity_cny=None, liquidity_over_budget_frequency=None)
    if recommend:
        choices = recommend(dict(**decision,candidates=candidates))
        for key in choices:
            if key not in decision['ranking'] or candidates[key]['issues']:
                raise ValueError('推荐不在通过硬约束的集合内')
            if key not in picks:
                picks.append(key)
        decision.update(recommendation_id=choices[0],backup_id=choices[1] if len(choices)>1 else None)
    if propose:
        candidate = propose(legs, residual, candidates, decision, rules)
        if candidate not in decision['ranking'] or candidates[candidate]['issues']:
            raise ValueError('模型候选不在本轮可行集合')
        if candidate not in picks:
            picks.append(candidate)
    # Marginal changes are probes only. They cannot expand the frozen eligible set.
    neighbours = {}
    for key in picks:
        moves = []
        for i, (qid, qty) in enumerate(plans[key]):
            offer = quotes[qid]
            cap = comparison.quantity_limit(residual[offer['expiry']], offer['capacity_tonnes'],
                                            rules['max_coverage'])
            for size in (qty - 1, qty + 1):
                if not 0 < size <= cap:
                    continue
                actions = list(plans[key])
                actions[i] = (qid, size)
                row = deterministic(actions)
                moves.append(dict(series=offer['series'], tonnes=size, from_tonnes=qty,
                                  issues=row['issues'], worst_cny=row['worst_contribution_cny'], peak_cny=row['peak_cny']))
        neighbours[key] = moves

    # Holdouts remain invisible to both the advisor and the reference calculation.
    holdouts = {}
    for label, paths in windows.items():
        if label == 'DECISION':
            continue
        baseline = [_margin(legs, path, indices) for path in paths]
        holdouts[label] = {key: _metrics(plans[key], cash_windows[label], baseline, policy) for key in picks}
    for key, row in candidates.items():
        samples = [row, *(values[key] for values in holdouts.values() if key in values)]
        row['review_windows'] = [name for name, sample in zip(['PRIMARY', *holdouts], samples)
                                 if sample['liquidity_over_budget_frequency']]
        row['risk_status'] = ('EXCLUDED' if row['issues'] else 'NOT_SIMULATED' if not windows else
                              'REVIEW' if row['review_windows'] else 'CLEAR')
    return {'business_legs': legs, 'spot_sensitivity_tonnes': spot,
            **({'futures_priced_business_sensitivity_tonnes': futures_business} if any(futures_business.values()) else {}),
            'existing_sensitivity_tonnes': existing, 'residual_tonnes': residual, 'stress_baseline': stress_base,
            'candidates': candidates, 'holdouts': holdouts, 'quantity_sensitivity': neighbours, **decision}


def _observed_path(observed, series, dates):
    source = observed['replay']
    anchor = observed['future']['value']
    relative = (1.0, *(source[day]['future'] / anchor for day in dates[1:]))
    path = {'SPOT': (observed['spot']['value'], *(source[day]['spot'] for day in dates[1:])),
            **{key: tuple(row['forward'] * factor for factor in relative) for key, row in series.items()}}
    return anchor, relative, path


def _add_historical_replay(results, case, series, dates, indices, per_unit):
    observed = case['observed_market']
    source = observed['replay']
    missing = [day for day in dates[1:] if day not in source]
    if missing:
        for profile in results.values():
            profile['historical_proxy_replay'] = {'status': 'MISSING_MARKET_DATES', 'missing_dates': missing}
        return
    anchor, relative, path = _observed_path(observed, series, dates)
    cash = per_unit(path)
    for profile in results.values():
        for selected in profile['comparison_ids']:
            _replay_candidate(profile, selected, cash, path, indices, dates, anchor, relative)
        profile['historical_proxy_replay'] = profile['replays'][profile['reference_id']]


def _replay_candidate(profile, selected, cash, path, indices, dates, anchor, relative):
    baseline = _margin(profile['business_legs'], path, indices)
    offers = profile['candidates'][selected]['legs']
    actions = tuple((row['quote_id'], row['quantity_tonnes']) for row in offers)
    pnl, cost, liquidity = _plan_cash(actions, cash)
    daily_baseline = dict.fromkeys(dates, 0.0)
    for leg in profile['business_legs']:
        daily_baseline[leg['dates'][-1]] += _margin([leg], path, indices)
    day_pnl, day_liquidity = [0.0] * len(dates), [0.0] * len(dates)
    settlements = []
    for offer in offers:
        qty, unit = offer['quantity_tonnes'], cash[offer['quote_id']]
        end = indices[offer['expiry']]
        day_pnl[0] -= qty * (unit.premium + unit.fee)
        day_pnl[end] -= qty * unit.funding
        series_path = path[offer['series']]
        if offer['product'] == 'FUTURE':
            for index in range(1, end + 1):
                day_pnl[index] += qty * offer['direction'] * (series_path[index] - series_path[index - 1])
        else:
            day_pnl[end] += qty * unit.gross
        for index, amount in enumerate(unit.liquidity):
            day_liquidity[index] += qty * amount
        settlement = {'offer_id': offer['quote_id'], 'date': offer['expiry'],
                      'settlement_proxy_cny_per_tonne': series_path[end], 'gross_pnl_cny': qty * unit.gross,
                      'premium_cny': qty * unit.premium, 'fees_cny': qty * unit.fee,
                      'funding_cny': qty * unit.funding, 'net_pnl_cny': qty * unit.pnl}
        if 'observation_dates' in offer:
            observations = {day: series_path[indices[day]] for day in offer['observation_dates']}
            settlement['observations_cny_per_tonne'] = observations
            settlement['path_result'] = path_option_state(offer, observations)
        settlements.append(settlement)
    daily = []
    cumulative_pnl = cumulative_baseline = 0.0
    for index, day in enumerate(dates):
        cumulative_pnl += day_pnl[index]
        cumulative_baseline += daily_baseline[day]
        daily.append({'date': day, 'observed_spot_cny_per_tonne': path['SPOT'][index],
                      'observed_continuous_cny_per_tonne': anchor * relative[index],
                      'liquidity_cny': day_liquidity[index], 'incremental_net_cashflow_cny': day_pnl[index],
                      'cumulative_incremental_net_pnl_cny': cumulative_pnl,
                      'cumulative_baseline_contribution_cny': cumulative_baseline})
    if not all(math.isclose(actual, expected, abs_tol=0.01) for actual, expected in
               ((cumulative_pnl, pnl), (cumulative_baseline, baseline), (max(day_liquidity), liquidity))):
        raise ValueError('历史回放逐日损益或资金与汇总结果对账失败')
    profile.setdefault('replays', {})[selected] = {'status': 'COMPLETE', 'from': dates[0], 'to': dates[-1],
        'decision_candidate': selected, 'baseline_contribution_cny': baseline,
        'adopted_contribution_cny': baseline + pnl, 'incremental_net_pnl_cny': pnl,
        'cost_cny': cost, 'peak_liquidity_cny': liquidity, 'settlements': settlements, 'daily': daily}


def run_multibatch(case, *, progress=None, propose=None, assess=None, advisor=None, dynamic=True):
    """Return candidate terms, deterministic selections and independent synthetic comparisons."""
    emit = progress or (lambda *_: None)
    emit('EXPOSURE', 'START', '核对业务腿、定价日、期货月份与预算')
    if (not isinstance(case, dict) or case.get('classification') != TEST_ONLY
            or case.get('version') not in ('2', '2.1', '2.2', '2.3') or case.get('currency') != 'CNY'):
        raise ValueError('仅接受 CNY 的 SYNTHETIC_TEST_ONLY v2 案例')
    policy = case['policy']
    for key in ('premium_budget_cny', 'incremental_liquidity_budget_cny', 'minimum_contribution_cny'):
        _number(policy[key])
    if (not 0 < _number(policy['tail_fraction']) <= 1 or not policy['quantity_fractions']
            or any(not 0 < _number(x) <= 1 for x in policy['quantity_fractions'])):
        raise ValueError('尾部比例或数量档无效')
    params = case['quotes']
    for key in ('implied_volatility', 'annual_funding_rate', 'option_half_spread_cny_per_tonne',
                'round_trip_fee_cny_per_tonne_per_leg', 'margin_rate', 'otc_initial_collateral_rate',
                'barrier_distance_cny_per_tonne', 'collar_otm_cny_per_tonne'):
        _number(params[key])
    series = _keyed(params['series'])
    ends = [contract['hedge_end'] for contract in series.values()]
    if len(ends) != 2 or ends != sorted(set(ends)) or ends[0] <= case['as_of']:
        raise ValueError('仿真要求两段按时间排序的套保期限')
    dates = _day_grid(date.fromisoformat(case['as_of']), date.fromisoformat(ends[-1]))
    if not dates or dates[0] != case['as_of']:
        raise ValueError('估值日期必须是仿真工作日')
    indices = {day: index for index, day in enumerate(dates)}
    for contract in series.values():
        _number(contract['forward'], max(1, params['collar_otm_cny_per_tonne'] + 2001,
                                         params['barrier_distance_cny_per_tonne'] + 1))
        if type(contract['quote_capacity_tonnes']) is not int or contract['quote_capacity_tonnes'] <= 0:
            raise ValueError('报价容量必须为正整数吨')
        if contract['observations'][-1:] != [contract['hedge_end']]:
            raise ValueError('观察日期必须包含最后结算日')
        _fixings(contract['observations'], indices)
    business = case['business']
    profiles = _keyed(business['profiles'])
    ledgers = {key: _business_legs(business, profile, series, indices) for key, profile in profiles.items()}
    residual = _exposure(next(iter(ledgers.values())), series)[-1]
    if assess:
        _, _, existing, net = _exposure(ledgers["BASE"],series)
        assess(ledgers["BASE"],net,existing,policy)
    emit('EXPOSURE', 'DONE', f'核定 {len(next(iter(ledgers.values())))} 条业务腿，首个场景 ' +
         ' / '.join(f'{day} {amount:+g} 吨' for day, amount in residual.items()))
    emit('PATHS', 'START', '冻结压力情景，按需生成补充风险样本')
    stress, windows, market_model = _market_paths(case, dates, series)
    emit('PATHS', 'DONE', f'{len(windows)} 组模型窗口 × 每组 {len(windows.get("DECISION", ())):,} 条路径，另有 {len(stress)} 条固定压力路径')
    rules = comparison.protocol(policy, stress)
    emit('QUOTES', 'START', '核验条款、复核主估值，按行权方式和观察日期选择适用的对照模型')
    terms = _quote_terms(case, series)
    input_hash = _digest(case)
    routes = pricing_routes(case, series, terms, input_hash)
    if advisor:
        if propose:
            raise ValueError("旧版候选回放与新版推荐不能混用")
        advisor.design(ledgers["BASE"],_exposure(ledgers["BASE"],series)[-1],terms,rules)
    quotes, alternatives, records = pricing.evaluate_book(case, series, terms, routes)
    pricing_extensions.extend(case, records)
    for key, record in records.items():
        route = routes['by_quote'][key]
        route.update(comparison_status=record['status'], comparison_models=list(record['models'])[1:],
                     out_of_scope=record.get('out_of_scope',{}), excluded_models=record['excluded'])
    compared = sum(r['status']=='COMPARED' for r in records.values())
    emit('QUOTES', 'DONE', f'{len(quotes)} 档可用，{compared} 档完成跨模型对照，'
         f'{len(terms)-len(quotes)} 档停估')
    day_fractions = [(date.fromisoformat(right) - date.fromisoformat(left)).days / 365
                     for left, right in zip(dates, dates[1:])]

    def per_unit(path):
        return {key: _unit_cash(offer, path, indices, day_fractions, params) for key, offer in quotes.items()}

    emit('RANK', 'START', '计算套保现金流，检查权利金与压力资金门槛后排序')
    cash_stress = {key: per_unit(path) for key, path in stress.items()}
    cash_windows = {key: [per_unit(path) for path in paths] for key, paths in windows.items()}
    # Retain the full original candidate grid; do not resample business or market paths.
    def comparison_run(legs, overrides):
        trial_cash = {name: {**cash_stress[name], **{
            key: _unit_cash(offer, path, indices, day_fractions, params)
            for key, offer in overrides.items()}} for name, path in stress.items()}
        return _evaluate_profile(legs, series, {**quotes, **overrides}, indices, stress, {},
                                 trial_cash, {}, policy, rules)

    results, trials = {}, {}
    sensitivity, screen = None, {}
    if dynamic and "BASE" in ledgers:
        from .dynamic_risk import WindowRisk
        sensitivity = WindowRisk(case,series,_exposure(ledgers["BASE"],series)[-1],ledgers["BASE"])

    def recommend(book):
        expanded = dict(book,comparison_ids=book["ranking"])
        trials["BASE"] = model_robustness.assess(expanded,alternatives,records,
                          lambda overrides: comparison_run(ledgers["BASE"],overrides))
        if sensitivity:
            screen.update(sensitivity.screen(book))
            book["dynamic"] = screen
        return advisor.recommend(book,trials["BASE"],records)

    for key,legs in ledgers.items():
        row = _evaluate_profile(legs,series,quotes,indices,stress,windows,cash_stress,cash_windows,policy,rules,
            propose if key=="BASE" else None, recommend if key=="BASE" and advisor else None)
        results[key] = dict(label=profiles[key]['label'], **row)
        if key in trials:
            # Persist only the comparison rows consumed by the viewer and report.
            for t in trials[key].values():
                t["options"] = {k:t["options"][k] for k in row["comparison_ids"]}
        else:
            trials[key] = model_robustness.assess(row,alternatives,records,
                          lambda overrides: comparison_run(legs,overrides))
    # No independent quote sample exists in this case. Never score synthetic asks.
    market_check = market_errors([], (pricing.BASE,pricing.NORMAL,*pricing_extensions.MODELS),
                                 calibration_ids=(), minimum_count=1)
    review = dict(version=pricing.VERSION, input_hash=input_hash, by_quote=records,
                  comparisons=trials, protocol_hash=_digest({'rules': rules, 'stress': stress}),
                  market_validation=market_check)
    emit('RANK', 'DONE', f'共比较 {sum(len(row["candidates"]) for row in results.values())} 个方案，'
         f'{sum(len(row["ranking"]) for row in results.values())} 个通过仿真门槛')
    emit('CONTRACT', 'START', '逐腿生成合约条款、理论价值及五项希腊字母')
    for row in results.values():
        row['comparison_contracts'] = {key: selected_contract(key, row['candidates'][key], series, case)
                                       for key in row['comparison_ids']}
        # Local v2 viewer alias only. No downstream designation is made.
        row['selected_contract'] = row['comparison_contracts'][row['reference_id']]
    analysis = {}
    if sensitivity:
        base = results["BASE"]
        evidence = sensitivity.details(base,screen or sensitivity.screen(base),input_hash,review["protocol_hash"])
        analysis.update(dynamic_assessment=evidence,dynamic_hash=_digest(evidence))
    done = sum(row['selected_contract']['greeks']['status'] == 'COMPLETE' for row in results.values())
    emit('CONTRACT', 'DONE', f'{len(results)} 个场景完成合约结果，{done} 个场景完成全部五项希腊字母')
    if case.get('observed_market'):
        emit('REPLAY', 'START', '冻结各比较方案，使用估值日后的现货和期货代理回放')
        _add_historical_replay(results, case, series, dates, indices, per_unit)
        complete = sum(row['historical_proxy_replay']['status'] == 'COMPLETE' for row in results.values())
        emit('REPLAY', 'DONE', f'{complete}/{len(results)} 个场景完成 {dates[0]} 至 {dates[-1]} 的历史代理回放与逐日对账')
    return {'status': 'SYNTHETIC_MULTIBATCH_COMPLETE', 'classification': TEST_ONLY, 'input_hash': input_hash,
            **({'advice':advisor.finish()} if advisor else {}),
            **analysis, 'pricing_routes': routes,
            'pricing_assessment': review, 'pricing_hash': _digest(review),
            'inputs': case, 'quotes': quotes, 'dates': dates, 'stress_paths': stress, 'market_model': market_model,
            'path_hashes': {key: _digest(paths) for key, paths in windows.items()},
            'decision_method': comparison.VERSION, 'evaluation_protocol': rules,
            'protocol_hash': review['protocol_hash'], 'profiles': results}
