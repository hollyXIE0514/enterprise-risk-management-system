"""Price one preselected synthetic procurement case and explain the result."""

from __future__ import annotations

import copy
import math
import re
from dataclasses import asdict
from datetime import date, datetime

from .simulation_american_call import value_american_call
from .simulation_batch_greeks import GREEK_LABELS, GREEK_STATUS_LABELS
from .simulation_batch_replay import REPLAY_SCENARIO_NAMES
from .simulation_path_options import ASIAN_PRODUCTS, PATH_OPTION_PRODUCTS
from .simulation_assumptions import _digest, assess_simulation_exposure, freeze_assumptions
from .simulation_candidates import check_candidate_terms
from .simulation_evaluation import evaluate_candidates, long_call_funding_cost


TEST_ONLY = 'SYNTHETIC_TEST_ONLY'
CAP_LABELS = {
    'requested_quantity': '目标数量', 'residual_exposure': '剩余敞口',
    'quote_capacity': '合成报价容量', 'premium_budget': '权利金预算',
    'liquidity_budget': '流动性预算',
    'collar_quote_and_budget': '领口报价和资金约束', 'model_proposed_size': 'LLM 建议数量',
}


def call_quantity_limits(quote: dict, request: int, residual: float, assumptions, discount: float) -> dict:
    premium, fee, capacity = (quote[k] for k in ('premium_cny_per_tonne', 'option_fee_cny_per_lot',
                                                 'quoted_quantity_tonnes'))
    if (any(type(v) not in (float, int) or not math.isfinite(v) for v in (premium, fee, discount))
            or premium <= 0 or fee < 0 or not 0 < discount <= 1
            or type(capacity) is not int or capacity < 0):
        raise ValueError('无效的合成报价、容量或贴现因子')
    per_tonne_peak = premium + fee + long_call_funding_cost(premium, discount)
    return {'requested_quantity': request, 'residual_exposure': math.floor(residual),
            'quote_capacity': capacity,
            'premium_budget': math.floor(assumptions['premium_budget_cny'] / premium),
            'liquidity_budget': math.floor(assumptions['liquidity_budget_cny'] / per_tonne_peak)}


def _scenarios_at_fixing(source_scenarios, as_of: date, point: date) -> list[dict]:
    ids = [row['scenario_id'] for row in source_scenarios]
    if not {'BASE', 'DOWN', 'UP'} <= set(ids) or len(ids) != len(set(ids)):
        raise ValueError('示例必须各有一个持平、下跌和上涨情景，情景编号不可重复')
    scenarios = []
    for row in source_scenarios:
        sid = row['scenario_id']
        dated_path = row.get('exercise_price_path')
        if not isinstance(dated_path, list) or not dated_path:
            raise ValueError(f'情景 {sid} 缺少逐日价格路径')
        path_to_point = []
        previous_day = None
        for observation in dated_path:
            try:
                day = date.fromisoformat(observation['date'])
                price = observation['future_cny_per_tonne']
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f'情景 {sid} 路径的日期或价格字段无效') from error
            if (day < as_of or (previous_day is not None and day <= previous_day)
                    or type(price) not in (float, int) or not math.isfinite(price) or price <= 0):
                raise ValueError(f'情景 {sid} 路径价格必须为正，日期必须递增且无重复')
            previous_day = day
            if day <= point:
                path_to_point.append({'date': day.isoformat(), 'future_cny_per_tonne': price})
        if not path_to_point or path_to_point[-1]['date'] != point.isoformat():
            raise ValueError(f'情景 {sid} 缺少点价日 {point} 的价格')
        prices = [observation['future_cny_per_tonne'] for observation in path_to_point]
        scenarios.append({'scenario_id': sid, 'kind': row['kind'], 'pricing_date': point.isoformat(),
                          'future_cny_per_tonne': prices[-1], 'future_path_cny_per_tonne': prices,
                          'exercise_price_path': path_to_point})
    levels = {row['scenario_id']: row['future_cny_per_tonne'] for row in scenarios}
    if not levels['DOWN'] < levels['BASE'] < levels['UP']:
        raise ValueError('持平、下跌与上涨情景的点价日价格顺序无效')
    return scenarios


def _stress_scenarios(source_rows, definitions, point):
    by_id = {row['scenario_id']: row for row in source_rows}
    paired = []
    for case in definitions:
        if case['pricing_date'] != point.isoformat():
            continue
        sid = case['scenario_id']
        base = by_id[case['base_scenario_id']]
        overrides = case['price_overrides_cny_per_tonne']
        if sid not in REPLAY_SCENARIO_NAMES or not set(overrides) <= {
                row['date'] for row in base['exercise_price_path']}:
            raise ValueError('补充压力情景的编号或观察日期无效')
        path = [{'date': row['date'],
                 'future_cny_per_tonne': overrides.get(row['date'], row['future_cny_per_tonne'])}
                for row in base['exercise_price_path']]
        paired.append({'scenario_id': sid, 'kind': 'STRESS', 'exercise_price_path': path})
    return paired


def prepare_batch_example(base: dict, spec: dict, *, requested_tonnes: int | None = None,
                          premium_budget_cny: float | None = None,
                          liquidity_budget_cny: float | None = None):
    if spec.get('classification') != TEST_ONLY or spec.get('version') != '1':
        raise ValueError('示例输入必须是已知版本的合成数据')
    batch = spec['batch']
    quote_set = spec['option_quote_set']
    quotes = quote_set['quotes']
    if not isinstance(quotes, list) or not quotes:
        raise ValueError('缺少美式看涨示例报价')
    quote_ids = [q['quote_id'] for q in quotes]
    if any(not isinstance(q, str) or not q for q in quote_ids) or len(set(quote_ids)) != len(quote_ids):
        raise ValueError('示例报价编号缺失或重复')
    quote = quotes[0]
    start, end, point, expiry = (date.fromisoformat(value) for value in (
        batch['pricing_window_start'], batch['pricing_window_end'],
        batch['pricing_date'], quote['expiry']))
    as_of = datetime.fromisoformat(base['manifest']['as_of']).date()
    if not as_of < start <= point <= end or point != expiry:
        raise ValueError('示例点价日必须在窗口内，并与持有到期的期权到期日一致')
    if (batch['underlying_quote_id'] != quote['underlying_quote_id'] or
            not batch.get('batch_id') or not batch.get('pricing_basis')):
        raise ValueError('采购批次与合约标的未匹配')
    inventory = batch['inventory_consumed_tonnes']
    if type(inventory) not in (int, float) or not math.isfinite(inventory) or inventory < 0:
        raise ValueError('无效的库存假设')

    overrides = {k: v for k, v in {
        'requested_tonnes': requested_tonnes,
        'premium_budget_cny': premium_budget_cny,
        'liquidity_budget_cny': liquidity_budget_cny,
    }.items() if v is not None}
    request = overrides.get('requested_tonnes', spec['requested_tonnes'])
    if type(request) is not int or request <= 0:
        raise ValueError('目标覆盖量必须为正整数吨')
    assumptions = {k: overrides.get(k, v) for k, v in spec['assumptions'].items()}
    fixture = copy.deepcopy(base)
    fixture['simulation_option_quotes'] = quote_set
    if 'collar_quote_set' in spec:
        fixture['simulation_collar_quotes'] = spec['collar_quote_set']
    if 'path_option_quote_set' in spec:
        fixture['simulation_path_option_quotes'] = spec['path_option_quote_set']
    fixture['enterprise_test_ledger']['inventory_consumed_tonnes'] = inventory
    fixture['batch_example'] = {'batch': batch, 'requested_tonnes': request,
                                'futures_quote_capacity_tonnes': spec.get('futures_quote_capacity_tonnes', 0),
                                'source': spec['source'], 'version': spec['version']}
    source_set = base['scenario_set']
    definitions = spec.get('path_stress_cases', [])
    source_rows = source_set['scenarios']
    extra_rows = _stress_scenarios(source_rows, definitions, point)
    scenarios = _scenarios_at_fixing([*source_rows, *extra_rows], as_of, point)
    scenario_basis = {'pricing_date': point.isoformat(), 'source_scenario_set_id': source_set['scenario_set_id'],
                      'source_scenario_set_hash': source_set['input_hash'], 'source_path': 'exercise_price_path'}
    if extra_rows:
        scenario_basis['synthetic_stress_definitions'] = [case for case in definitions
                                                          if case['pricing_date'] == point.isoformat()]
    scenario_set = fixture['scenario_set']
    scenario_set.update(scenarios=scenarios, pricing_basis=scenario_basis)
    scenario_set['input_hash'] = _digest({key: value for key, value in scenario_set.items() if key != 'input_hash'})
    frozen = freeze_assumptions(assumptions, fixture, prompt_version='batch-example-v2',
                                response_id='local-synthetic-input')
    exposure = assess_simulation_exposure(frozen)
    residual = exposure['residual_tonnes']
    discount = next(q['fields']['price_or_volatility']['value']
                    for snapshot in fixture['input_bundle']['market_snapshots']
                    for q in snapshot['quotes'] if q['quote_id'] == 'SYN_DISCOUNT_FACTOR')
    caps = call_quantity_limits(quote, request, residual, assumptions, discount)
    quantity = min(caps.values())
    result = {
        'kind': 'SimulatedProcurementOptionExample', 'classification': TEST_ONLY,
        'status': 'EXAMPLE_SUSPENDED', 'contract': None, 'issues': [],
        'generation_id': frozen.generation_id, 'input_hash': frozen.input_hash,
        'market_hash': frozen.market_hash, 'input_version': spec['version'],
        'as_of': fixture['manifest']['as_of'], 'option_quote_version': quote_set['version'],
        'assumption_source': spec['source'], 'overrides': overrides,
        'batch': batch, 'assumptions': assumptions, 'exposure': exposure,
        'coverage': {'requested_tonnes': request, 'residual_tonnes': residual,
                     'limits_tonnes': caps,
                     'limiting_constraints': [key for key, limit in caps.items() if limit == quantity],
                     'covered_tonnes': 0, 'uncovered_tonnes': residual, 'coverage_ratio': 0.0},
        'option_quote': quote,
        'option_quote_catalog': quotes,
        'discount_factor': discount,
        'market_inputs': fixture['input_bundle']['market_snapshots'],
        'scenario_basis': scenario_basis,
        'scenario_inputs': scenarios,
        'cashflow_inputs': {
            'fixed_purchase_price': fixture['input_bundle']['exposure_inputs'][0]['business_legs'][0]['fields']['fixed_purchase_price']['value'],
            'sale_base_price': fixture['input_bundle']['exposure_inputs'][0]['business_legs'][1]['fields']['price_formula']['value']['expression']['args'][0]['value'],
            'inventory_book_cost_per_tonne': fixture['enterprise_test_ledger']['inventory_book_cost_cny_per_tonne'],
        },
    }
    return frozen, fixture, result


def run_batch_example(base: dict, spec: dict, **overrides) -> dict:
    frozen, fixture, result = prepare_batch_example(base, spec, **overrides)
    quote, batch = result['option_quote'], result['batch']
    quantity = min(result['coverage']['limits_tonnes'].values())
    if quantity == 0:
        result['issues'] = ['预算或报价容量不足以覆盖一吨']
        return result

    terms = {'candidate_id': 'BATCH_AMERICAN_CALL', 'product': 'AMERICAN_CALL',
             'contract_month': quote['contract_month'], 'direction': 'LONG',
             'quantity_tonnes': quantity, 'quote_id': batch['underlying_quote_id'],
             'premium_quote_id': quote['quote_id'], 'exercise_style': 'AMERICAN',
             'strike_cny_per_tonne': quote['strike_cny_per_tonne']}
    decision = check_candidate_terms(terms, frozen, fixture)
    if not decision.accepted:
        result['issues'] = list(decision.issues)
        return result
    scenarios = result['scenario_inputs']
    value = value_american_call(decision, fixture, scenarios)
    result['valuation'] = asdict(value)
    if value.status != 'TEST_CHECKED':
        result['issues'] = list(value.issues)
        return result
    evaluations = evaluate_candidates(frozen, [decision], [value], scenarios)
    evaluation = evaluations.candidates[decision.candidate_id]
    if not evaluation['eligible']:
        result['issues'] = list(evaluation['issues'])
        return result
    scenario_rows = {sid: {
        **row, 'baseline_cashflow_cny': evaluations.baseline[sid],
        'gross_option_payoff_cny': value.scenario_cashflows[sid]['exercise_future_pnl_cny'],
        'cashflow_improvement_cny': row['enterprise_cashflow_cny'] - evaluations.baseline[sid],
    } for sid, row in evaluation['scenarios'].items()}
    peak = max(row['peak_liquidity_cny'] for row in scenario_rows.values())
    residual = result['coverage']['residual_tonnes']
    fee = quote['option_fee_cny_per_lot']
    result['coverage'].update(covered_tonnes=quantity, uncovered_tonnes=residual - quantity,
                              coverage_ratio=quantity / residual)
    result.update(status='EXAMPLE_COMPLETE', scenarios=scenario_rows,
                  scenario_set_hash=evaluations.scenario_set_hash,
                  contract={**terms, 'venue': 'GFEX', 'underlying_product_code': 'LC',
                            'synthetic_calendar': True, 'tonnes_per_lot': 1,
                            'expiry': quote['expiry'], 'batch_id': batch['batch_id'],
                            'premium_paid_cny': value.premium_paid_cny,
                            'fee_cny': quantity * fee, 'peak_liquidity_cny': peak,
                            'settlement_policy': '仿真持有至到期，价内行权后立即平掉所得期货',
                            'executable': False})
    return result


def render_example_contract(result: dict) -> str:
    contract, batch, coverage = result['contract'], result['batch'], result['coverage']
    product = contract['product']
    name = contract.get('product_name', '广期所碳酸锂期货美式看涨期权')
    pricing = result.get('pricing')
    if pricing is None:
        valuation = result['valuation']
        pricing = {'model_price_per_tonne': valuation['model_price_per_tonne'],
                   'independent_price_per_tonne': valuation['independent_fd_price_per_tonne'],
                   'independent_method': '有限差分'}
    coverage_label = '部分覆盖' if coverage['uncovered_tonnes'] else '名义全量覆盖'
    limits = '、'.join(CAP_LABELS[k] for k in coverage['limiting_constraints'])
    lines = [
        f'# 湖南裕能案例｜{name}示例合约', '',
        f'**示例合约已生成｜{coverage_label}**', '',
        '采购条款、行情及成本均为仿真假设。本文件供计算和方案讨论，合约标识与日历为合成设定。', '',
        '| 条款 | 示例值 |', '| --- | --- |',
        f'| 衍生品品种与方向 | 买入{name} |' if product != 'OTC_COLLAR'
        else f'| 衍生品品种与方向 | {name}，买入看涨、卖出看跌 |',
        f"| 交易场所 | {'场外' if contract['venue'] == 'OTC' else '场内 · 广州期货交易所（仿真）'} |",
        f"| 定价模型与方法 | {contract.get('pricing_model_name', '对数正态期货美式定价 · 二叉树')} |",
        f"| 估值时点 | {result['as_of']} |",
        f"| 采购批次 | {batch['batch_id']} |",
        f"| 点价窗口 | {batch['pricing_window_start']} 至 {batch['pricing_window_end']} |",
        f"| 示例点价日 | {batch['pricing_date']} |",
        f"| 点价基准与标的 | {batch['pricing_basis']}，LC {contract['contract_month']} |",
        f"| 数量 | {contract['quantity_tonnes']:,} 吨，每手 1 吨 |",
    ]
    if contract.get('expiry'):
        lines.append(f"| 期权到期日 | {contract['expiry']} |")
    if product == 'AMERICAN_CALL':
        lines.append(f"| 看涨执行价 | {contract['strike_cny_per_tonne']:,.2f} 元/吨 |")
    elif product in PATH_OPTION_PRODUCTS:
        lines.extend([f"| 执行价 | {contract['strike_cny_per_tonne']:,.2f} 元/吨 |",
                      f"| 合约观察日 | {'、'.join(contract['observation_dates'])} |"])
        if product in ASIAN_PRODUCTS:
            lines.append('| 均价口径 | 观察价格的等权算术平均 |')
        else:
            kinds = {'UP_IN': '上敲入', 'UP_OUT': '上敲出', 'DOWN_IN': '下敲入', 'DOWN_OUT': '下敲出'}
            trigger = '触及即计入' if contract['touch_rule'] == 'AT_OR_BEYOND' else '严格越过才计入'
            lines.append(f"| 固定障碍 | {kinds[contract['barrier_type']]}，"
                         f"{contract['barrier_cny_per_tonne']:,.2f} 元/吨，仅在观察日监测，{trigger} |")
    elif product == 'OTC_COLLAR':
        lines.extend([f"| 买入看涨执行价 | {contract['call_strike_cny_per_tonne']:,.2f} 元/吨 |",
                      f"| 卖出看跌执行价 | {contract['put_strike_cny_per_tonne']:,.2f} 元/吨 |",
                      f"| 合成初始担保 | {contract['collateral_rule']['initial_cny_per_tonne']:,.2f} 元/吨 |"])
    if product == 'FUTURE':
        lines.append(f"| 期货建仓价 | {pricing['entry_price_per_tonne']:,.2f} 元/吨 |")
    else:
        premium = (contract['premium_cny_per_tonne'] if 'premium_cny_per_tonne' in contract
                   else result['option_quote']['premium_cny_per_tonne'])
        lines.extend([f"| 合成净权利金 | {premium:,.2f} 元/吨，合计 {contract['premium_paid_cny']:,.2f} 元 |",
                      f"| 理论价与独立复核价 | {pricing['model_price_per_tonne']:,.2f} 和 "
                      f"{pricing['independent_price_per_tonne']:,.2f} 元/吨（{pricing['independent_method']}复核） |"])
        if product in PATH_OPTION_PRODUCTS:
            lines.append(f"| 主估值抽样标准误 | {pricing['standard_error_cny_per_tonne']:,.2f} 元/吨 |")
    base_row = result['scenarios']['BASE']
    total_cost = base_row['premium_paid_cny'] + base_row['fee_cny'] + base_row['funding_cost_cny']
    lines.extend([
        f"| 手续费 | {base_row['fee_cny']:,.2f} 元 |",
        f"| 资金成本 | {base_row['funding_cost_cny']:,.2f} 元 |",
        f"| 权利金、手续费和资金成本合计 | {total_cost:,.2f} 元 |",
        f"| 情景资金峰值 | {contract['peak_liquidity_cny']:,.2f} 元 |",
        f"| 结算规则 | {contract['settlement_policy']} |", '',
    ])
    if result.get('review'):
        # Keep provider text as a plain explanation in the Markdown artifact.
        review = result['review']
        design = result['contract_designs'][contract['candidate_id']]

        def plain(note):
            return re.sub(r'([\\`*_\[\]<>!&#~])', r'\\\1', note)

        lines.extend(['## 合约设计与审查', '',
                      f"- **设计依据**　{plain(design['design_reason'])}",
                      '- **LLM 业务审查通过**　详细业务理由和剩余风险意见见计算结果中的 `review`。'])
        costs = result['comparisons'][review['candidate_id']]['cost_basis']
        if product != 'FUTURE':
            pct = costs['quote_minus_model_pct']
            ratio = f"（{pct:+.2f}%）" if pct is not None else ''
            lines.append(f"- **报价与理论价差额**　{costs['quote_minus_model_cny_per_tonne']:+,.2f} 元/吨"
                         f"{ratio}，合计 {costs['quote_minus_model_total_cny']:+,.2f} 元。")
        if review['quote_tradeoff']:
            lines.append(f"- **LLM 报价判断**　{plain(review['quote_tradeoff'])}")
        lines.extend(['- **代码复核通过**　已核对 LLM 引用的合约条款和比较指标。', '',
                      '| 候选方案 | 状态 | 上涨时现金流变化（元） | 下跌时现金流变化（元） | 资金峰值（元） |',
                      '| --- | --- | ---: | ---: | ---: |'])
        for candidate, comparison in result['comparisons'].items():
            name = comparison['product_name']
            if not comparison['eligible']:
                lines.append(f'| {name} | 未通过核验 | — | — | — |')
                continue
            status = '入选' if candidate == review['candidate_id'] else '参评未入选'
            m = comparison['metrics']
            lines.append(f"| {name} | {status} | {m['UP_cashflow_improvement_cny']:+,.2f} | "
                         f"{m['DOWN_cashflow_improvement_cny']:+,.2f} | {m['peak_liquidity_cny']:,.2f} |")
        lines.append('| 不新增衍生品 | 比较基线 | 0.00 | 0.00 | 0.00 |')
        lines.append('')
    if greeks := result.get('greeks'):
        lines.extend(['## 希腊字母与头寸敏感度', '',
                      '口径为估值时点的新增衍生品头寸。Delta 表示等值期货吨数，它随市场变化。', '',
                      '| 指标 | 每吨合约 | 整笔头寸 | 计算状态 |', '| --- | ---: | ---: | --- |'])
        for key, (label, unit, position_unit) in GREEK_LABELS.items():
            metric = greeks['metrics'].get(key, {'per_tonne': None, 'status': 'UNAVAILABLE'})
            per_tonne = metric['per_tonne']
            unit_text = f"{per_tonne:+,.4f} {unit}" if per_tonne is not None else '—'
            position_text = f"{metric['position']:+,.2f} {position_unit}" if per_tonne is not None else '—'
            lines.append(f"| {label} | {unit_text} | {position_text} | {GREEK_STATUS_LABELS[metric['status']]} |")
        if greeks.get('issue'):
            lines.extend(['', greeks['issue']])
        if product != 'FUTURE':
            lines.extend(['', 'Gamma 按标的价格上涨 1,000 元/吨折算 Delta 的局部变化。'
                          'Theta 按自然日折算，期货价格、波动率和年化贴现率固定。'
                          'Vega 与 Rho 均以相应年化因子上升 1 个百分点计。'])
        lines.append('')
    lines.extend([
        '## 风险效果摘要', '',
        f"剩余敞口的计算为未点价采购 {result['exposure']['purchase_tonnes']:g} 吨，减去销售价格联动折算的 {result['exposure']['sale_tonnes']:g} 吨和已有期货保护 {result['exposure']['existing_hedge_tonnes']:g} 吨。", '',
        f"剩余敞口 **{coverage['residual_tonnes']:,.2f} 吨**，本单名义覆盖 **{coverage['covered_tonnes']:,} 吨（{coverage['coverage_ratio']:.2%}）**，未覆盖 **{coverage['uncovered_tonnes']:,.2f} 吨**。本次数量约束为**{limits}**。", '',
        '采购点价、衍生品结算和期货资金压力共用截至点价日的同一条合成价格路径。'
        '下表已计入已有期货保护，金额以元计。', '',
        '| 情景 | 点价日标的价格（元/吨） | 衍生品毛收益 | 不新增衍生品 | 新增衍生品后 | 改善金额 |',
        '| --- | ---: | ---: | ---: | ---: | ---: |',
    ])
    for item in result['scenario_inputs']:
        sid = item['scenario_id']
        row = result['scenarios'][sid]
        lines.append(f"| {REPLAY_SCENARIO_NAMES.get(sid, sid)} | {item['future_cny_per_tonne']:,.2f} | "
                     f"{row['gross_option_payoff_cny']:,.2f} | {row['baseline_cashflow_cny']:,.2f} | "
                     f"{row['enterprise_cashflow_cny']:,.2f} | {row['cashflow_improvement_cny']:,.2f} |")
    if product == 'AMERICAN_CALL':
        down = result['scenarios']['DOWN']['cashflow_improvement_cny']
        break_even = contract['strike_cny_per_tonne'] + total_cost / coverage['covered_tonnes']
        lines.extend(['', f'下跌情景较不新增衍生品的现金流变化为 {down:+,.2f} 元，已扣除权利金、手续费和资金成本。',
                      f'按本示例的零基差和持有到期假设，点价日标的价格约为 {break_even:,.2f} 元/吨时，'
                      '新增期权的收益恰好覆盖上述成本。'])
    if product in PATH_OPTION_PRODUCTS:
        lines.append('')
        for sid, cashflow in result['valuation']['scenario_cashflows'].items():
            state = cashflow['path_state']
            if product in ASIAN_PRODUCTS:
                note = f"均价 {state['observed_average_cny_per_tonne']:,.2f} 元/吨，"
                note += f"相对采购点价 {state['average_minus_procurement_fixing_cny_per_tonne']:+,.2f} 元/吨"
            else:
                note = ('已触障' if state['barrier_hit'] else '未触障') + '，'
                note += '期权有效' if state['active_at_expiry'] else '期权无效'
            lines.append(f"- {REPLAY_SCENARIO_NAMES[sid]}情景　{note}。")
    if replay := result.get('replay'):
        mark = '每日盯市结算额' if product == 'FUTURE' else '期权理论价值（结算前）'
        lines.extend(['', '## 合成行情回放', '',
                      f"回放期间为 {replay['start_date']} 至 {replay['close_date']}，使用本轮入选条款和参与方案比较的合成逐日路径。"
                      '权利金和手续费在建仓日入账，资金成本和该批业务在点价日入账。'
                      '资金占用含全期资金成本预留，担保资金单独记录。', ''])
        if product != 'FUTURE':
            lines.extend(['回放固定年化波动率和贴现率，剩余期限随日期递减。期权按约定持有至点价日。', ''])
        lines.extend([f'| 路径 | 观测点数 | {mark}最低 / 最高（元） | 资金峰值（元） | 期末净改善（元） |',
                      '| --- | ---: | ---: | ---: | ---: |'])
        for sid, row in replay['scenarios'].items():
            name = REPLAY_SCENARIO_NAMES[sid]
            if row['status'] == 'COMPLETE':
                lines.append(f"| {name} | {len(row['days'])} | {row['min_position_mark_cny']:,.2f} / "
                             f"{row['max_position_mark_cny']:,.2f} | {row['peak_liquidity_cny']:,.2f} | "
                             f"{row['net_improvement_cny']:+,.2f} |")
            else:
                lines.append(f"| {name} | — | — | — | 停估 |")
        lines.extend(['', '每条成功路径的逐日估值、已结算现金流及对账结果见计算 JSON 的 `replay`。'])
    lines.extend(['', '剩余未覆盖敞口仍受采购价格影响。调整采购批次、数量或预算后，应重新匹配报价并复算。'
                  '点价日、到期日或基差变化时需同步核对合约和估值输入。',
                  f"计算依据见同目录 `计算结果.json`。仿真输入指纹为 `{result['input_hash']}`。", ''])
    return '\n'.join(lines)
