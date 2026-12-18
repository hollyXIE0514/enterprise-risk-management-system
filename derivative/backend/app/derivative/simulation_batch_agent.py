"""LLM proposals and selection on a frozen procurement-batch fixture."""

from __future__ import annotations

import math
from dataclasses import asdict

from .simulation_american_call import value_american_call
from .simulation_batch_example import call_quantity_limits, prepare_batch_example
from .simulation_batch_greeks import selected_position_greeks
from .simulation_batch_replay import replay_selected_batch
from .simulation_candidates import check_candidate_terms, collar_addendum_issue, collar_max_quantity
from .simulation_collar import value_collar
from .simulation_evaluation import evaluate_candidates
from .simulation_llm import SimulationLlmPort, request_stage
from .simulation_path_options import PATH_MODEL, PATH_OPTION_PRODUCTS, path_quote_issue, path_quote_terms, value_path_option
from .simulation_risk_comparison import prepare_pilot_paths, run_pilot_comparison


PROMPT_VERSION = 'batch-agent-v7'
PRODUCT_NAMES = {'AMERICAN_CALL': '广期所碳酸锂期货美式看涨期权',
                 'FUTURE': '广期所碳酸锂期货', 'OTC_COLLAR': '场外碳酸锂欧式领口期权',
                 'OTC_ASIAN_CALL': '场外碳酸锂亚式看涨期权', 'OTC_ASIAN_PUT': '场外碳酸锂亚式看跌期权',
                 'OTC_BARRIER_CALL': '场外碳酸锂障碍看涨期权', 'OTC_BARRIER_PUT': '场外碳酸锂障碍看跌期权'}
MODELS = {
    'AMERICAN_CALL': {'AMERICAN_LOGNORMAL_TREE': '对数正态期货美式定价 · 二叉树',
                      'AMERICAN_LOGNORMAL_FD': '对数正态期货美式定价 · 有限差分'},
    'FUTURE': {'FUTURE_DAILY_SETTLEMENT': '合成期货报价 · 盯市压力与平仓损益'},
    'OTC_COLLAR': {'EUROPEAN_BLACK76': 'Black 76 欧式两腿净价 · 独立积分复核'},
    **{product: {PATH_MODEL: '对数正态路径 · 最后观察条件定价与全路径复核'}
       for product in PATH_OPTION_PRODUCTS},
}
OPTION_PRICERS = {'AMERICAN_CALL': value_american_call, 'OTC_COLLAR': value_collar,
                  **dict.fromkeys(PATH_OPTION_PRODUCTS, value_path_option)}


def _candidate_catalog(frozen, fixture, result):
    batch = result['batch']
    quote = result['option_quote']
    request = result['coverage']['requested_tonnes']
    residual = math.floor(result['coverage']['residual_tonnes'])
    scenarios = result['scenario_inputs']
    common = {'direction': 'LONG', 'quote_id': batch['underlying_quote_id'],
              'contract_month': quote['contract_month']}
    catalog = {}
    exclusions = {}
    rejected_limits = result['rejected_offer_limits'] = []
    quote_preview = result['display_option_quotes'] = []
    stress_funding = result['stress_liquidity_per_tonne_by_offer'] = {}
    shown_fields = ('quote_id', 'side', 'premium_cny_per_tonne', 'quoted_quantity_tonnes',
                    'strike_cny_per_tonne', 'barrier_cny_per_tonne', 'barrier_type', 'expiry',
                    'observation_dates', 'option_fee_cny_per_lot', 'fee_cny_per_tonne')

    def add(product, offer_id, terms, limits, details, *, quotes=()):
        cap = min(limits.values())
        if cap < 1:
            exclusions[product] = '数量或资金上限不足一手'
            rejected_limits.append({'product': product, 'offer_id': offer_id, 'limits_tonnes': limits,
                                    'details': details})
            return
        entry = catalog.setdefault(product, {'product': product, 'name': PRODUCT_NAMES[product],
            'offers': [], 'pricing_models': [{'id': key, 'name': value}
                                             for key, value in MODELS[product].items()]})
        entry['offers'].append({'offer_id': offer_id, 'max_quantity_tonnes': cap,
                               'limits_tonnes': limits, 'terms': terms, 'details': details,
                               'protection_end_date': batch['pricing_date']})
        quote_preview.extend({'product': product, **{key: row[key] for key in shown_fields if key in row}}
                             for row in quotes)

    exclusions['AMERICAN_CALL'] = '当前批次没有可用的看涨报价'
    for call in result['option_quote_catalog']:
        if call['expiry'] != batch['pricing_date']:
            continue
        terms = {**common, 'premium_quote_id': call['quote_id'], 'exercise_style': 'AMERICAN',
                 'strike_cny_per_tonne': call['strike_cny_per_tonne']}
        caps = call_quantity_limits(call, request, residual, frozen.assumptions, result['discount_factor'])
        if min(caps.values()) > 0:
            probe = check_candidate_terms({**terms, 'candidate_id': 'AMERICAN_CALL',
                                           'product': 'AMERICAN_CALL', 'quantity_tonnes': 1}, frozen, fixture)
            if not probe.accepted:
                exclusions['AMERICAN_CALL'] = '；'.join(probe.issues)
                continue
        add('AMERICAN_CALL', call['quote_id'], terms, caps, {
            'expiry': call['expiry'], 'premium_cny_per_tonne': call['premium_cny_per_tonne'],
            'tradeoff': '保留跌价收益，买入时支付权利金'}, quotes=(call,))

    futures_capacity = fixture['batch_example']['futures_quote_capacity_tonnes']
    if type(futures_capacity) is not int or futures_capacity < 0:
        raise ValueError('无效的期货合成报价容量')
    one = check_candidate_terms({**common, 'product': 'FUTURE', 'candidate_id': 'FUTURE',
                                 'quantity_tonnes': 1}, frozen, fixture)
    if one.accepted:
        evaluated = evaluate_candidates(frozen, [one], [], scenarios).candidates['FUTURE']
        per_tonne = max(s['peak_liquidity_cny'] for s in evaluated['scenarios'].values())
        stress_funding[common['quote_id']] = per_tonne
        margin_cap = (math.floor(frozen.assumptions['liquidity_budget_cny'] / per_tonne)
                      if per_tonne > 0 else request)
        add('FUTURE', common['quote_id'], common, {'requested_quantity': request, 'residual_exposure': residual,
                                                'quote_capacity': futures_capacity, 'liquidity_budget': margin_cap},
            {'close_date': batch['pricing_date'], 'tradeoff': '双向锁价，承担每日盯市及保证金压力'})
    else:
        exclusions['FUTURE'] = '；'.join(one.issues)

    collar = fixture.get('simulation_collar_quotes')
    if collar_addendum_issue(fixture):
        exclusions['OTC_COLLAR'] = '当前批次没有匹配点价日且通过核验的两腿报价'
    else:
        listed = collar.get('quotes')
        legs = {q.get('right'): q for q in listed if isinstance(q, dict)
                and q.get('right') in ('CALL', 'PUT')} if isinstance(listed, list) else {}
        if set(legs) != {'CALL', 'PUT'} or len(listed) != 2 or any(
                not {'quote_id', 'strike_cny_per_tonne'} <= leg.keys() for leg in legs.values()):
            exclusions['OTC_COLLAR'] = '领口报价缺少有效的看涨或看跌腿'
        else:
            call, put = legs['CALL'], legs['PUT']
            terms = {**common, 'exercise_style': 'EUROPEAN',
                     'call_quote_id': call['quote_id'], 'put_quote_id': put['quote_id'],
                     'call_strike_cny_per_tonne': call['strike_cny_per_tonne'],
                     'put_strike_cny_per_tonne': put['strike_cny_per_tonne']}
            probe = check_candidate_terms({**terms, 'candidate_id': 'OTC_COLLAR',
                                           'product': 'OTC_COLLAR', 'quantity_tonnes': 1}, frozen, fixture)
            if probe.accepted:
                add('OTC_COLLAR', collar['quote_pair_id'], terms,
                    {'requested_quantity': request, 'residual_exposure': residual,
                     'collar_quote_and_budget': collar_max_quantity(frozen, fixture)},
                     {'expiry': collar['expiry'], 'tradeoff': '买入看涨并卖出看跌，权利金较低但承担下跌义务'},
                     quotes=(call, put))
            else:
                exclusions['OTC_COLLAR'] = '；'.join(probe.issues)

    for product in sorted(PATH_OPTION_PRODUCTS):
        exclusions[product] = '当前批次没有该方向的场外报价'
    path_set = fixture.get('simulation_path_option_quotes')
    listed = path_set.get('quotes') if isinstance(path_set, dict) else None
    path_quotes = listed if isinstance(listed, list) else []
    for path_quote in path_quotes:
        product = path_quote.get('product') if isinstance(path_quote, dict) else None
        if not isinstance(product, str) or product not in PATH_OPTION_PRODUCTS:
            continue
        issue = path_quote_issue(fixture, path_quote)
        if issue:
            exclusions[product] = issue
            continue
        terms = path_quote_terms(path_quote)
        caps = call_quantity_limits(path_quote, request, residual, frozen.assumptions, result['discount_factor'])
        if min(caps.values()) > 0:
            probe = check_candidate_terms({**terms, 'candidate_id': product, 'product': product,
                                           'quantity_tonnes': 1}, frozen, fixture)
            if not probe.accepted:
                exclusions[product] = '；'.join(probe.issues)
                continue
        add(product, path_quote['quote_id'], terms, caps, {
            'expiry': path_quote['expiry'], 'premium_cny_per_tonne': path_quote['premium_cny_per_tonne'],
            'tradeoff': ('支付按障碍触发状态，部分不利路径可能无赔付' if 'barrier_type' in terms
                          else '按约定日期的平均价格结算，与单日采购点价存在错配')}, quotes=(path_quote,))
    return catalog, {p: reason for p, reason in exclusions.items() if p not in catalog}


def _same_fields(received, expected):
    return (isinstance(received, dict) and received.keys() == expected.keys() and
            all(not isinstance(received[k], bool) and received[k] == value for k, value in expected.items()))


def _business_note(raw, field):
    value = raw[field]
    if not isinstance(value, str):
        raise ValueError(f'缺少文字说明 {field}')
    note = ' '.join(value.split())
    if not note or len(note) > 300 or not all(c.isprintable() and not c.isdecimal() for c in note):
        raise ValueError(f'文字说明 {field} 应使用中文定性判断，数值由代码展示')
    return note


def _check_proposals(raw, catalog):
    checked = {}
    for item in raw['candidates']:
        if not isinstance(item, dict) or set(item) != {'product', 'pricing_model_id', 'quantity_tonnes',
                                                     'offer_id', 'terms', 'protection_end_date', 'design_reason'}:
            raise ValueError('提案字段不符合要求')
        product = item['product']
        model = item['pricing_model_id']
        qty = item['quantity_tonnes']
        if (not isinstance(product, str) or product not in catalog or product in checked or
                not isinstance(model, str) or model not in MODELS[product] or type(qty) is not int):
            raise ValueError('提案的产品、定价模型或数量超出本批次可用范围')
        offer = next((offer for offer in catalog[product]['offers'] if offer['offer_id'] == item['offer_id']), None)
        if (offer is None or not 0 < qty <= offer['max_quantity_tonnes'] or
                item['protection_end_date'] != offer['protection_end_date'] or
                not _same_fields(item['terms'], offer['terms'])):
            raise ValueError(f'{product} 提案与冻结报价、经济条款、保护日期或数量上限不匹配')
        checked[product] = ({**item, 'terms': dict(offer['terms']),
                             'design_reason': _business_note(item, 'design_reason')}, offer)
    if set(checked) != set(catalog):
        raise ValueError('应为每项可用产品提供一个可比较提案')
    return {product: checked[product] for product in catalog}


def _check_selection(raw, eligible):
    selected, peer = raw['candidate_id'], raw['comparison_id']
    if selected == peer or selected not in eligible or peer not in eligible:
        raise ValueError('所选方案和对比项必须是不同的合格候选或基线')
    verdict = raw['verdict']
    if verdict not in ('APPROVE', 'REVISE', 'NO_TRADE') or (selected == 'BASELINE') != (verdict == 'NO_TRADE'):
        raise ValueError('审查结论与所选方案不一致')
    if not _same_fields(raw['reviewed_terms'], eligible[selected]['review_terms']):
        raise ValueError('审查引用的合约字段与核验结果不一致')
    evidence = raw['evidence']
    if (not isinstance(evidence, dict) or set(evidence) != {selected, peer} or
            any(not _same_fields(evidence[cid], eligible[cid]['metrics']) for cid in (selected, peer))):
        raise ValueError('审查必须准确引用所选方案和对比项的代码指标')
    selected_quote_gap = eligible[selected]['cost_basis'].get('quote_minus_model_total_cny', 0)
    if selected_quote_gap > 0 and not raw['quote_tradeoff'].strip():
        raise ValueError('所选期权报价高于理论价，须解释报价溢价与保护效果的取舍')
    quote_tradeoff = _business_note(raw, 'quote_tradeoff') if raw['quote_tradeoff'].strip() else ''
    return {**raw, 'reason': _business_note(raw, 'reason'),
            'quote_tradeoff': quote_tradeoff, 'remaining_risk': _business_note(raw, 'remaining_risk'),
            'code_reference_check': 'PASSED'}


def _pricing_summary(product, model, value, result):
    if product == 'FUTURE':
        ref = next(q['fields']['price_or_volatility']['value'] for s in result['market_inputs']
                   for q in s['quotes'] if q['quote_id'] == result['batch']['underlying_quote_id'])
        return {'model_price_per_tonne': None, 'entry_price_per_tonne': ref}
    if product == 'OTC_COLLAR':
        return {'model_price_per_tonne': value.model_price_per_tonne,
                'independent_price_per_tonne': value.independent_quadrature_price_per_tonne,
                'independent_method': '高斯积分'}
    if product in PATH_OPTION_PRODUCTS:
        return {'model_price_per_tonne': value.model_price_per_tonne,
                'independent_price_per_tonne': value.independent_path_price_per_tonne,
                'independent_method': '独立全路径抽样',
                'standard_error_cny_per_tonne': value.diagnostics['main_standard_error_cny_per_tonne']}
    tree, fd = value.model_price_per_tonne, value.independent_fd_price_per_tonne
    if model == 'AMERICAN_LOGNORMAL_FD':
        return {'model_price_per_tonne': fd, 'independent_price_per_tonne': tree,
                'independent_method': '二叉树'}
    return {'model_price_per_tonne': tree, 'independent_price_per_tonne': fd,
            'independent_method': '有限差分'}


def _cost_basis(row, quantity, model_price=None):
    premium, fee, funding = (row[key] for key in ('premium_paid_cny', 'fee_cny', 'funding_cost_cny'))
    costs = {'premium_paid_cny': round(premium, 2), 'fee_cny': round(fee, 2),
             'funding_cost_cny': round(funding, 2),
             'total_cost_before_payoff_cny': round(premium + fee + funding, 2)}
    if model_price is not None:
        quote = premium / quantity
        gap = quote - model_price
        costs.update(quote_cny_per_tonne=round(quote, 2), model_cny_per_tonne=round(model_price, 2),
                     quote_minus_model_cny_per_tonne=round(gap, 2),
                     quote_minus_model_total_cny=round(gap * quantity, 2),
                     quote_minus_model_pct=round(100 * gap / model_price, 2) if model_price > 0 else None)
    return costs


def run_batch_agent(port: SimulationLlmPort, base: dict, spec: dict, *, progress=None,
                    market_risk_inputs=None, **overrides) -> dict:
    emit = progress or (lambda *_: None)
    emit('校验单批仿真输入', 'START', '核对点价日与价格路径')
    try:
        frozen, fixture, result = prepare_batch_example(base, spec, **overrides)
    except ValueError as error:
        emit('校验单批仿真输入', 'STOPPED', str(error))
        raise
    emit('校验单批仿真输入', 'DONE', f"情景价格及资金压力统一截至 {result['batch']['pricing_date']}")
    pilot_paths = None
    if market_risk_inputs is not None:
        emit('价格风险仿真', 'START', '生成期现联合价格路径')
        try:
            pilot_paths = prepare_pilot_paths(result, fixture, market_risk_inputs)
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            result['market_risk_pilot'] = {'status': 'SUSPENDED', 'classification': result['classification'],
                                           'issue': str(error)}
            emit('价格风险仿真', 'STOPPED', result['market_risk_pilot']['issue'])
    emit('核定敞口', 'START', '核定单批采购剩余敞口和报价容量')
    catalog, excluded = _candidate_catalog(frozen, fixture, result)
    result['available_products'] = list(catalog)
    result['excluded_products'] = excluded
    result['candidate_catalog'] = catalog
    residual = result['coverage']['residual_tonnes']
    emit('核定敞口', 'DONE', f'剩余 {residual:g} 吨，可比较 {len(catalog)} 种产品')
    if pilot_paths is not None:
        try:
            pilot = run_pilot_comparison(frozen, fixture, result['scenario_inputs'], catalog,
                                         *pilot_paths, market_risk_inputs, option_pricers=OPTION_PRICERS)
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            pilot = {'status': 'SUSPENDED', 'classification': result['classification'], 'issue': str(error)}
            emit('价格风险仿真', 'STOPPED', pilot['issue'])
        else:
            emit('价格风险仿真', 'DONE', f"{len(pilot['model_paths'])} 条路径完成两组选品比较")
        result['market_risk_pilot'] = pilot
    llm = result['llm'] = {'model': getattr(port, 'model', None), 'prompt_version': PROMPT_VERSION,
                           'thinking_mode': getattr(port, 'thinking_mode', None),
                           'response_ids': {}, 'requests': []}

    def ask(stage, payload, validate):
        guidance = {}
        for attempt in range(2):
            emit(stage, 'START', None if not attempt else '上次回复未通过校验，正在请求修正')
            try:
                raw = request_stage(port, stage, {**payload, **guidance}, max_revisions=0)
                response_id = getattr(port, 'last_response_id', None)
                llm['requests'].append({'stage': stage, 'response_id': response_id,
                                        'response_model': getattr(port, 'last_response_model', None),
                                        'system_fingerprint': getattr(port, 'last_system_fingerprint', None),
                                        'temperature': (getattr(port, 'temperature', None)
                                                        if getattr(port, 'temperature_supported', False) else None)})
                checked = validate(raw)
            except ValueError as error:
                guidance = {'validation_issue': str(error)}
                continue
            llm['response_ids'][stage] = response_id
            return checked
        emit(stage, 'STOPPED', guidance['validation_issue'])
        result['issues'] = [guidance['validation_issue']]
        return None

    proposals = ask('BATCH_PROPOSALS', {
        'input_hash': frozen.input_hash, 'prompt_version': PROMPT_VERSION,
        'batch': result['batch'], 'assumptions': result['assumptions'],
        'residual_tonnes': residual, 'available_products': list(catalog.values()),
    }, lambda raw: _check_proposals(raw, catalog))
    if proposals is None:
        return result
    emit('BATCH_PROPOSALS', 'DONE', f'收到并检查 {len(proposals)} 个产品和定价方案')
    if not proposals:
        result['issues'] = ['当前预算或报价条件下没有可提出的合约']
        return result

    result['contract_designs'] = {product: design for product, (design, _) in proposals.items()}
    emit('条款校验', 'START', None)
    decisions = [check_candidate_terms({**design['terms'], 'candidate_id': product, 'product': product,
                                        'quantity_tonnes': design['quantity_tonnes']}, frozen, fixture)
                 for product, (design, _) in proposals.items()]
    emit('条款校验', 'DONE', f'{sum(d.accepted for d in decisions)} 个提案通过')
    emit('代码定价', 'START', None)
    scenarios = result['scenario_inputs']
    values = {}
    for decision in decisions:
        if decision.accepted and (price := OPTION_PRICERS.get(decision.product)):
            values[decision.candidate_id] = price(decision, fixture, scenarios)
    checked_values = sum(value.status == 'TEST_CHECKED' for value in values.values())
    emit('代码定价', 'DONE', f'{checked_values} 个期权通过独立复核，期货按合成报价核算')
    emit('情景与资金', 'START', None)
    evaluations = evaluate_candidates(frozen, decisions, list(values.values()), scenarios)
    result['fixed_baseline_components'] = dict(evaluations.baseline_components)
    result['fixed_baseline_cashflows'] = dict(evaluations.baseline)
    comparison = result['comparisons'] = {}
    for decision in decisions:
        cid = decision.candidate_id
        design, _ = proposals[cid]
        model, qty = design['pricing_model_id'], design['quantity_tonnes']
        value = values.get(cid)
        row = evaluations.candidates[cid]
        comparison[cid] = {'product': decision.product, 'product_name': PRODUCT_NAMES[cid], 'pricing_model_id': model,
                           'quantity_tonnes': qty, 'eligible': row['eligible'],
                           'issues': list(value.issues) if value and value.issues else row['issues']}
        if not row['eligible'] and row.get('scenarios'):
            comparison[cid]['fixed_peak_liquidity_cny'] = max(
                flow['peak_liquidity_cny'] for flow in row['scenarios'].values())
        if row['eligible']:
            comparison[cid]['review_terms'] = {**design['terms'], 'offer_id': design['offer_id'],
                'pricing_model_id': model, 'quantity_tonnes': qty,
                'protection_end_date': design['protection_end_date']}
            comparison[cid]['design_reason'] = design['design_reason']
            price_summary = _pricing_summary(cid, model, value, result)
            main_price = price_summary['model_price_per_tonne']
            comparison[cid]['pricing'] = price_summary
            comparison[cid]['cost_basis'] = _cost_basis(row['scenarios']['BASE'], qty, main_price)
            comparison[cid]['scenario_cashflow_improvement_cny'] = {
                sid: round(flow['enterprise_cashflow_cny'] - evaluations.baseline[sid], 2)
                for sid, flow in row['scenarios'].items()}
            if cid in PATH_OPTION_PRODUCTS:
                comparison[cid]['scenario_path_outcomes'] = {
                    sid: {**flow['path_state'], 'gross_payoff_cny': round(flow['gross_payoff_cny'], 2)}
                    for sid, flow in value.scenario_cashflows.items()}
            comparison[cid]['metrics'] = {
                'UP_cashflow_improvement_cny': round(row['scenarios']['UP']['enterprise_cashflow_cny'] - evaluations.baseline['UP'], 2),
                'DOWN_cashflow_improvement_cny': round(row['scenarios']['DOWN']['enterprise_cashflow_cny'] - evaluations.baseline['DOWN'], 2),
                'peak_liquidity_cny': round(max(s['peak_liquidity_cny'] for s in row['scenarios'].values()), 2),
                'premium_paid_cny': round(row['scenarios']['BASE']['premium_paid_cny'], 2),
                'uncovered_tonnes': round(residual - qty, 6)}
    eligible = {cid: row for cid, row in comparison.items() if row['eligible']}
    emit('情景与资金', 'DONE', f'{len(eligible)} 个候选通过预算和情景校验')
    if not eligible:
        result['issues'] = ['没有通过校验的候选合约']
        return result
    eligible['BASELINE'] = {'product': '不新增衍生品', 'product_name': '不新增衍生品',
        'scenario_cashflow_improvement_cny': dict.fromkeys(evaluations.baseline, 0),
        'review_terms': {}, 'cost_basis': _cost_basis({
        'premium_paid_cny': 0, 'fee_cny': 0, 'funding_cost_cny': 0}, 0), 'metrics': {
        'UP_cashflow_improvement_cny': 0, 'DOWN_cashflow_improvement_cny': 0,
        'peak_liquidity_cny': 0, 'premium_paid_cny': 0, 'uncovered_tonnes': round(residual, 6)}}
    result['review_candidate_ids'] = list(eligible)
    review = ask('BATCH_SELECTION', {'input_hash': frozen.input_hash,
        'batch': result['batch'], 'residual_tonnes': residual,
        'objective': result['assumptions']['objective'], 'eligible': eligible,
        'fixing_prices_cny_per_tonne': {row['scenario_id']: row['future_cny_per_tonne'] for row in scenarios}},
        lambda raw: _check_selection(raw, eligible))
    if review is None:
        return result
    result['review'] = review
    result['selection'] = {key: review[key] for key in ('candidate_id', 'comparison_id', 'reason')}
    cid = review['candidate_id']
    if review['verdict'] == 'REVISE':
        emit('BATCH_SELECTION', 'STOPPED', '业务审查要求修订 · ' + review['reason'])
        result['issues'] = ['业务审查要求修订 · ' + review['reason']]
        return result
    if review['verdict'] == 'NO_TRADE':
        emit('BATCH_SELECTION', 'DONE', '不新增衍生品 · ' + review['reason'])
        result['issues'] = ['模型选择不新增衍生品']
        return result
    emit('BATCH_SELECTION', 'DONE', '业务审查通过，代码已核对引用；详细理由见计算结果')
    design, offer = proposals[cid]
    result = _build_selected(result, next(d for d in decisions if d.candidate_id == cid),
                             design['pricing_model_id'], values.get(cid), evaluations, offer, fixture)
    emit('计算希腊字母', 'START', '按入选合约的主定价路线计算估值敏感度')
    greeks = selected_position_greeks(result['contract'], result['valuation'], result['pricing'])
    result['greeks'] = greeks
    if greeks['status'] == 'SUSPENDED':
        emit('计算希腊字母', 'STOPPED', greeks.get('issue', '可用结果未通过数值复核'))
    else:
        message = '部分指标未通过复核，详见计算结果' if greeks['status'] == 'PARTIAL' else '结果已核定'
        emit('计算希腊字母', 'DONE', message)
    replay_stage = '合成行情回放'
    emit(replay_stage, 'START', '沿冻结路径逐日重估和记录仿真现金流')
    replay = replay_selected_batch(result, progress=lambda detail: emit(replay_stage, 'START', detail))
    result['replay'] = replay
    passed = sum(row['status'] == 'COMPLETE' for row in replay['scenarios'].values())
    detail = f"{passed}/{len(replay['scenarios'])} 条路径的期末现金流及资金峰值对账通过"
    emit(replay_stage, 'DONE' if replay['status'] == 'COMPLETE' else 'STOPPED', detail)
    return result


def _build_selected(result, decision, model, value, evaluations, offer, fixture):
    terms = dict(decision.terms)
    cid, qty = decision.candidate_id, terms['quantity_tonnes']
    cases = evaluations.candidates[cid]['scenarios']
    pricing = _pricing_summary(cid, model, value, result)
    derivative_label = {'AMERICAN_CALL': '到期价内行权后立即平掉所得期货',
                        'OTC_COLLAR': '到期按两腿净额现金结算',
                        'FUTURE': '按冻结期货路径估算保证金压力，在采购点价日平仓'}.get(
                            cid, '按合约观察日确定最终收益，到期现金结算')
    rows = {sid: {**row, 'baseline_cashflow_cny': evaluations.baseline[sid],
                  'gross_option_payoff_cny': row['incremental_derivative_pnl_cny'] + row['premium_paid_cny'],
                  'cashflow_improvement_cny': row['enterprise_cashflow_cny'] - evaluations.baseline[sid]}
            for sid, row in cases.items()}
    coverage = result['coverage']
    limits = offer['limits_tonnes']
    residual = coverage['residual_tonnes']
    coverage.update(covered_tonnes=qty, uncovered_tonnes=residual - qty, coverage_ratio=qty / residual,
                    limits_tonnes=limits, limiting_constraints=(['model_proposed_size']
                        if qty < min(limits.values()) else [k for k, v in limits.items() if v == qty]))
    first = next(iter(cases.values()))
    contract = {**terms, 'product_name': PRODUCT_NAMES[cid],
                'offer_id': offer['offer_id'], 'protection_end_date': offer['protection_end_date'],
                'pricing_model_id': model, 'pricing_model_name': MODELS[cid][model],
                'venue': 'OTC' if cid.startswith('OTC_') else 'GFEX', 'underlying_product_code': 'LC',
                'synthetic_calendar': True, 'tonnes_per_lot': 1,
                'expiry': offer['details'].get('expiry'), 'close_date': result['batch']['pricing_date'],
                'batch_id': result['batch']['batch_id'], 'premium_paid_cny': first['premium_paid_cny'],
                'premium_cny_per_tonne': first['premium_paid_cny'] / qty,
                'fee_cny': first['fee_cny'],
                'peak_liquidity_cny': max(row['peak_liquidity_cny'] for row in cases.values()),
                'settlement_policy': derivative_label, 'executable': False}
    if cid == 'AMERICAN_CALL':
        result['option_quote'] = next(q for q in result['option_quote_catalog']
                                      if q['quote_id'] == offer['offer_id'])
    if cid == 'OTC_COLLAR':
        collar = fixture['simulation_collar_quotes']
        contract['quote_pair_id'] = collar['quote_pair_id']
        contract['legs'] = [{**q, 'position_side': 'LONG' if q['right'] == 'CALL' else 'SHORT',
                             'quantity_tonnes': qty} for q in collar['quotes']]
        contract['collateral_rule'] = collar['collateral_rule']
    result.update(status='EXAMPLE_COMPLETE', contract=contract, valuation=asdict(value) if value else None,
                  pricing=pricing, scenarios=rows, scenario_set_hash=evaluations.scenario_set_hash)
    return result
