"""Read-only terminal views of one saved synthetic procurement run."""

from .simulation_batch_agent import PRODUCT_NAMES
from .simulation_batch_example import CAP_LABELS
from .simulation_batch_greeks import GREEK_LABELS, GREEK_STATUS_LABELS
from .simulation_batch_replay import REPLAY_SCENARIO_NAMES


BATCH_SOURCE = '单批看涨示例输入_v1.json'
BUSINESS_SOURCE = '单企业业务基线.json'
PILOT_SOURCE = 'lithium_carbonate_market_risk_pilot_v1.json'
VERDICTS = {'APPROVE': '通过', 'REVISE': '待修订', 'NO_TRADE': '不新增套保'}
ISSUES = {'liquidity_budget_exceeded': '固定压力资金需求超过预算',
          'margin_budget_exceeded': '初始保证金超过预算',
          'premium_budget_exceeded': '权利金超过预算',
          'option_valuation_not_checked': '期权估值未通过核验'}


def _money(value, unit='元'):
    return f'{value:,.2f} {unit}' if value is not None else '缺数'


def _number(value):
    return f'{value:g}' if value is not None else '缺数'


def _percent(value):
    return f'{value * 100:.12g}%' if value is not None else '缺数'


def _name(product):
    return '不新增套保' if product == 'BASELINE' else PRODUCT_NAMES.get(product, product)


def _pilot_pick(pilot, key):
    terms = pilot['candidate_terms'].get(key, {})
    return f"{_number(terms['quantity_tonnes'])} 吨{_name(terms['product'])}" if terms else _name('BASELINE')


def _completed_pilot(result):
    pilot = result.get('market_risk_pilot') or {}
    return pilot if pilot.get('status') == 'COMPLETE' else None


def _pick(title, choices, ask, say):
    """Choose a displayed key. Enter, EOF or Ctrl+C return from the view."""
    while True:
        say(title)
        say('  '.join(f'[{key}] {label}' for key, label in choices.items()))
        try:
            key = ask('请选择（回车返回）：').strip()
        except (EOFError, KeyboardInterrupt):
            return '0'
        if not key or key in choices:
            return key or '0'
        say('请输入菜单里显示的编号。')


def show_batch_result(result, output_dir, *, ask=None, say=print):
    """Print the summary and let an interactive viewer inspect the same run."""
    batch = result.get('batch') or {}
    coverage = result.get('coverage') or {}
    contract = result.get('contract') or {}
    catalog = result.get('candidate_catalog') or {}
    review = result.get('review') or {}
    pilot = _completed_pilot(result)
    say(f"\nDerivative 本轮结果｜碳酸锂采购仿真｜运行 {output_dir.name}")
    say(f"批次 {batch.get('batch_id', '缺数')} · 剩余敞口 {_number(coverage.get('residual_tonnes'))} 吨")
    if pilot:
        say(f"{len(catalog)} 类产品 · {len(pilot['candidate_terms'])} 个衍生品方案 + 不新增套保")
        say(f"固定压力首选：{_pilot_pick(pilot, pilot['control_candidate_id'])}")
        say(f"GARCH＋FHS 首选：{_pilot_pick(pilot, pilot['model_candidate_id'])}")
    else:
        say(f"{len(catalog)} 类产品进入报价候选")
        pending = result.get('market_risk_pilot') or {}
        say(f"价格模型：停估 · {pending.get('issue', '结果缺失')}" if pending else '价格模型：未运行')
    verdict = VERDICTS.get(review.get('verdict'), '未完成')
    if contract:
        say(f"合约审查：{verdict} · {_number(contract['quantity_tonnes'])} 吨{contract['product_name']}")
        say(f'示例合约：{output_dir / "示例合约.md"}')
    else:
        issues = _issues(result.get('issues', ()))
        say(f'合约审查：{verdict}' + (f' · {issues}' if issues else ''))
    say(f'计算结果：{output_dir / "计算结果.json"}')
    if ask is None:
        return
    main_menu = {'1': '查看输入明细', '2': '查看输出明细', '0': '结束'}
    while (choice := _pick('\n运行明细', main_menu, ask, say)) != '0':
        if choice == '1':
            _show_inputs(result, say)
            if _pick('\n输入明细', {'1': '逐档查看产品报价', '0': '返回'}, ask, say) == '1':
                _show_quotes(result, say)
        else:
            _show_outputs(result, ask, say)


def _show_inputs(result, say):
    batch, a = result.get('batch', {}), result.get('assumptions', {})
    say('\n业务数据｜本轮实际用值 · 取值来源 · 数据状态')
    for label, owner, field, unit in (
        ('采购量', a, 'purchase_tonnes', '吨'), ('已锁价', a, 'fixed_purchase_tonnes', '吨'),
        ('销售量', a, 'sale_tonnes', '吨'), ('用于本批的库存', batch, 'inventory_consumed_tonnes', '吨'),
        ('已有多头期货', a, 'existing_future_tonnes', '吨'),
    ):
        say(f'{label}：{_number(owner.get(field))} {unit}｜{BATCH_SOURCE}｜本轮仿真')
    link = a.get('sale_pass_through')
    say(f'售价联动：{_percent(link)}｜{BATCH_SOURCE}｜本轮仿真')
    say(f"点价日：{batch.get('pricing_date', '缺数')}｜点价基准：{batch.get('pricing_basis', '缺数')}")
    say(f"保护目标：{a.get('objective', '缺数')}｜{BATCH_SOURCE}｜输入版本 {result.get('input_version', '缺数')}")
    say('\n预算与限制')
    overrides = result.get('overrides', {})
    for label, field in (('权利金预算', 'premium_budget_cny'), ('资金预算', 'liquidity_budget_cny')):
        source = '命令行覆盖' if field in overrides else BATCH_SOURCE
        say(f'{label}：{_money(a.get(field))}｜{source}｜本轮仿真')
    source = '命令行覆盖' if 'requested_tonnes' in overrides else BATCH_SOURCE
    say(f"目标覆盖量：{_number(result.get('coverage', {}).get('requested_tonnes'))} 吨｜{source}｜本轮仿真")
    say('\n行情与报价')
    _show_market(result, say)
    offers = sum(len(entry['offers']) for entry in result.get('candidate_catalog', {}).values())
    say(f' {offers} 档报价通过候选入口检查｜报价条款版本 {result.get("option_quote_version", "缺数")}')
    say('\n情景与模型输入')
    fixed_count = len(result.get('scenario_inputs', ()))
    added = len(result.get('scenario_basis', {}).get('synthetic_stress_definitions', ()))
    say(f'固定压力情景：{fixed_count} 条｜{BUSINESS_SOURCE} {fixed_count - added} 条，{BATCH_SOURCE} 补充 {added} 条')
    pilot = _completed_pilot(result)
    if pilot:
        model = pilot['model_inputs']
        say(f"GARCH＋FHS · 历史冲击：{len(model['aligned_test_shocks'])} 对（合成） · "
            f"模拟路径：{len(pilot['model_paths']):,} 条 · 随机种子 {model['seed']}｜{PILOT_SOURCE}")
        say(f"估计日 {pilot['dates'][0]} → 点价日 {pilot['dates'][-1]} · 模型输入版本 {model['version']}")
        say(f"概率情景：{pilot['price_basis']['model_enterprise']}｜期货基准 {pilot['price_basis']['model_futures']}")
        say(f"仿真商品净支出预算阈值：{_money(pilot['protocol']['budget_cny'])}｜固定持平情景的不新增套保净支出")
        for name, key in (('企业价格', 'enterprise_garch'), ('期货价格', 'futures_garch')):
            values = model[key]
            say(f"{name}波动参数 ω={values['omega']:g} α={values['alpha']:g} β={values['beta']:g} "
                f"首期方差={values['next_variance']:g}")
    elif result.get('market_risk_pilot'):
        say(f"价格模型停估：{result['market_risk_pilot'].get('issue', '结果缺失')}")
    else:
        say('价格模型未运行，本轮使用固定情景。')


def _show_market(result, say):
    quotes = {row['quote_id']: row['fields']['price_or_volatility']['value']
              for snap in result.get('market_inputs', ()) for row in snap['quotes']}
    say(f"行情时点 {result.get('as_of', '缺数')} · 期货交割月 "
        f"{result.get('option_quote', {}).get('contract_month', '缺数')}｜{BUSINESS_SOURCE}｜本轮仿真")
    for field, label, unit in (('SYN_FUTURE_PRICE', '期货建仓价', '元/吨'), ('SYN_MARGIN_RATE', '期货保证金率', '%'),
                               ('SYN_OPTION_VOL', '期权估值年化波动率', '%'), ('SYN_FEE_PER_LOT', '期货手续费', '元/手')):
        value = quotes.get(field)
        shown = f'{value:.2%}' if unit == '%' and value is not None else _money(value, unit)
        say(f'  {label}：{shown}｜报价编号 {field}')
    say(f"  折现系数：{_number(result.get('discount_factor'))}｜报价编号 SYN_DISCOUNT_FACTOR")


def _show_quotes(result, say):
    say('\n通过展示核验的仿真报价与条款')
    for snapshot in result.get('market_inputs', ()):
        price = next((item for item in snapshot['quotes'] if item['quote_id'] == 'SYN_FUTURE_PRICE'), None)
        if price:
            say(f"期货｜{price['quote_id']}｜建仓价 {_money(price['fields']['price_or_volatility']['value'], '元/吨')}")
    for row in result.get('display_option_quotes', ()):
        side = {'ASK': '买入用卖方价', 'BID': '卖出用买方价'}.get(row.get('side'), '报价方向缺数')
        say(f"{_name(row['product'])}｜{row['quote_id']}｜{side}｜"
            f"权利金 {_money(row.get('premium_cny_per_tonne'), '元/吨')} · 容量 "
            f"{_number(row.get('quoted_quantity_tonnes'))} 吨｜{BATCH_SOURCE}")
        if 'option_fee_cny_per_lot' in row:
            say(f"  手续费 {_money(row['option_fee_cny_per_lot'], '元/手')}")
        elif 'fee_cny_per_tonne' in row:
            say(f"  手续费 {_money(row['fee_cny_per_tonne'], '元/吨')}")
        _show_terms(row, say)
    if result.get('excluded_products'):
        say('未通过核验的报价请查看「候选筛选」中的原因。')


def _show_terms(terms, say):
    barrier_type = terms.get('barrier_type', '')
    barrier_label = '敲出价' if barrier_type.endswith('OUT') else '敲入价'
    for key, label in (('strike_cny_per_tonne', '执行价'), ('call_strike_cny_per_tonne', '看涨执行价'),
                       ('put_strike_cny_per_tonne', '看跌执行价'), ('barrier_cny_per_tonne', barrier_label)):
        if key in terms:
            say(f'  {label} {_money(terms[key], "元/吨")}')
    if date := terms.get('expiry', terms.get('protection_end_date')):
        say(f'  到期或保护截止 {date}')
    if days := terms.get('observation_dates'):
        say('  约定观察日 ' + '、'.join(days))


def _show_outputs(result, ask, say):
    choices = {'1': '选品依据', '2': '保护边界和现金流', '3': '敞口计算',
               '4': '候选筛选', '5': '合约审查', '0': '返回'}
    actions = {'1': _show_selection, '2': lambda data, emit: _show_cashflows(data, ask, emit),
               '3': _show_exposure, '4': _show_candidates, '5': _show_review}
    while (choice := _pick('\n输出明细', choices, ask, say)) != '0':
        actions[choice](result, say)


def _show_exposure(result, say):
    say('\n敞口核定｜单位为吨')
    a, exposure = result.get('assumptions', {}), result.get('exposure', {})
    keys = ('purchase_tonnes', 'fixed_purchase_tonnes', 'sale_tonnes', 'sale_pass_through', 'existing_future_tonnes')
    if exposure.get('residual_tonnes') is None or any(a.get(key) is None for key in keys):
        say('缺少已核定的敞口或公式输入。')
        return
    purchase, fixed, sale, link, hedge = (a[key] for key in keys)
    total = exposure['residual_tonnes']
    say(f'{purchase:g} − {fixed:g} − {sale:g} × {_percent(link)} − {hedge:g} = {total:g} 吨')
    say('采购量 − 已锁价 − 销售联动折算量 − 已有期货保护 = 剩余涨价敞口')
    say(f'各分项见输入明细｜{BATCH_SOURCE}')
    if pilot := _completed_pilot(result):
        terms = pilot['candidate_terms'].get(pilot['model_candidate_id'], {})
        qty = terms.get('quantity_tonnes', 0)
        say(f'模型首选覆盖 {qty:g} 吨，未覆盖 {total - qty:g} 吨。实际赔付按合约条款。')
    if result.get('contract'):
        say(f"示例合约覆盖 {_number(result['coverage'].get('covered_tonnes'))} 吨，"
            f"未覆盖 {_number(result['coverage'].get('uncovered_tonnes'))} 吨。")


def _show_selection(result, say):
    say('\n选品依据')
    pilot = _completed_pilot(result)
    if pilot is None:
        say('当前可核对合约审查引用的固定情景比较。')
        _show_review(result, say)
        return
    control, model = pilot['control_candidate_id'], pilot['model_candidate_id']
    say('选品试验对比全部合格的报价和数量档。合约审查沿用每类产品一份提案及固定情景。')
    say('固定压力按最大净亏损、最差组平均亏损及复杂度比较。')
    say('模型组按最差 5% 平均超支、资金峰值 P95 比较，再并列时按固定压力排序。')
    say(f"金额比较容差 {_money(pilot['protocol']['tolerance_cny'])}｜"
        f"预算阈值 {_money(pilot['protocol']['budget_cny'])}")
    table = pilot['metrics']
    for title, winning, keys in (
        ('固定压力首选', control, ('stress_max_loss_cny', 'stress_worst_group_mean_loss_cny')),
        ('GARCH＋FHS 首选', model, ('tail_mean_overrun_cny', 'p95_peak_liquidity_cny')),
    ):
        say(f'{title}：{_pilot_pick(pilot, winning)}')
        if terms := pilot['candidate_terms'].get(winning):
            quotes = (terms.get('premium_quote_id') or terms.get('call_quote_id') or terms['quote_id'],
                      terms.get('put_quote_id'))
            say('  报价编号 ' + ' / '.join(quote for quote in quotes if quote))
            _show_terms(terms, say)
        _show_pick_numbers(table[winning], say)
        candidates = [cid for cid, row in table.items() if row['eligible'] and cid != winning]
        same = [cid for cid in candidates if pilot['candidate_terms'].get(cid, {}).get('quantity_tonnes')
                == pilot['candidate_terms'].get(winning, {}).get('quantity_tonnes')]
        if candidates:
            peer = min(same or candidates, key=lambda cid: tuple(table[cid][key] for key in keys) + (cid,))
            say(f"  {'同覆盖量备选' if same else '备选'}：{_pilot_pick(pilot, peer)}")
            _show_pick_numbers(table[peer], say)
    say(f"加入模型后的选择：{'保持一致' if control == model else '发生变化'}")


def _show_pick_numbers(row, say):
    say(f"  固定压力最大净亏损 {_money(row.get('stress_max_loss_cny'))} · "
        f"最差组平均亏损 {_money(row.get('stress_worst_group_mean_loss_cny'))}")
    say(f"  模型超支概率 {_percent(row.get('probability_budget_overrun'))} · "
        f"最差 5% 平均超支 {_money(row.get('tail_mean_overrun_cny'))} · "
        f"资金峰值 P95 {_money(row.get('p95_peak_liquidity_cny'))}")


def _show_cashflows(result, ask, say):
    pilot = _completed_pilot(result)
    if pilot:
        ids = tuple(dict.fromkeys((pilot['control_candidate_id'], pilot['model_candidate_id'])))
        choices = {str(i): _pilot_pick(pilot, key) for i, key in enumerate(ids, 1)}
        chosen = _pick('\n请选择要核对的方案', {**choices, '0': '返回'}, ask, say)
        if chosen == '0':
            return
        key = ids[int(chosen) - 1]
        terms = pilot['candidate_terms'].get(key, {})
        flows = dict(pilot['metrics'][key]['fixed_cashflows'])
        baseline = dict(pilot['metrics']['BASELINE']['fixed_cashflows'])
        components = dict(pilot.get('fixed_baseline_components', {}))
        scenarios = [*pilot['fixed_scenarios']]
        for row in _model_examples(pilot, key):
            sid = row['scenario_id']
            scenarios.append(row)
            flows[sid] = pilot['metrics'][key]['model_cashflows'][sid]
            baseline[sid] = pilot['metrics']['BASELINE']['model_cashflows'][sid]
            if sid in pilot.get('model_baseline_components', {}):
                components[sid] = pilot['model_baseline_components'][sid]
    else:
        terms = result.get('contract') or {}
        flows = result.get('scenarios', {})
        baseline = {sid: {'enterprise_cashflow_cny': value}
                    for sid, value in result.get('fixed_baseline_cashflows', {}).items()}
        if not flows:
            say('当前只可核对已完成的业务基线现金流。')
            flows = baseline
        components, scenarios = result.get('fixed_baseline_components', {}), result.get('scenario_inputs', ())
    choices = {str(index): row for index, row in enumerate(scenarios, 1) if row['scenario_id'] in flows}
    if not choices:
        say('本轮还没有可核对的固定情景。')
        return
    labels = {key: row.get('display_label', REPLAY_SCENARIO_NAMES.get(row['scenario_id'], row['scenario_id']))
              for key, row in choices.items()}
    chosen = _pick('\n选择情景查看路径、赔付和资金', {**labels, '0': '返回'}, ask, say)
    if chosen == '0':
        return
    scenario = choices[chosen]
    sid = scenario['scenario_id']
    flow = flows[sid]
    state = flow.get('path_state', {})
    if scenario.get('kind') == 'MODEL':
        say(f"\n{labels[chosen]}｜{sid}｜企业点价 {_money(scenario['enterprise_fixing_cny_per_tonne'], '元/吨')} · "
            f"模拟期货结算价 {_money(scenario['future_cny_per_tonne'], '元/吨')}")
    else:
        say(f"\n{labels[chosen]}｜点价日价格 {_money(scenario['future_cny_per_tonne'], '元/吨')}")
    if 'observation_dates' in terms:
        prices = {row['date']: row['future_cny_per_tonne'] for row in scenario['exercise_price_path']}
        say('约定观察价格：' + ' · '.join(f'{day} {_money(prices.get(day), "元/吨")}'
                                         for day in terms['observation_dates']))
    if 'barrier_hit' in state:
        inclusive = terms.get('touch_rule') == 'AT_OR_BEYOND'
        if terms.get('barrier_type', '').startswith('UP'):
            relation = '达到或高于' if inclusive else '高于'
        else:
            relation = '跌至或低于' if inclusive else '低于'
        hit = '有观察日' if state['barrier_hit'] else '约定观察日均未'
        say(f"{hit}{relation} {_money(terms['barrier_cny_per_tonne'], '元/吨')}｜"
            f"到期状态 {'生效' if state['active_at_expiry'] else '未生效'}")
    if 'observed_average_cny_per_tonne' in state:
        say(f"合约观察均价：{_money(state['observed_average_cny_per_tonne'], '元/吨')}")
    for key, label in (('purchase', '企业采购现金流'), ('sales', '企业销售现金流'),
                       ('existing_protection', '已有套保现金流'), ('inventory_book_cost', '库存成本')):
        say(f'{label}：{_money(components.get(sid, {}).get(key))}')
    say(f"不新增套保现金流：{_money(baseline.get(sid, {}).get('enterprise_cashflow_cny'))}")
    if 'incremental_derivative_pnl_cny' in flow:
        settlement = flow['incremental_derivative_pnl_cny'] + flow['premium_paid_cny']
        say(f'衍生品结算额：{_money(settlement)}（扣权利金前）')
        say(f"权利金 {_money(flow['premium_paid_cny'])} · 手续费 {_money(flow['fee_cny'])} · "
            f"资金成本 {_money(flow['funding_cost_cny'])}")
        say(f"方案后商品净现金流：{_money(flow['enterprise_cashflow_cny'])} · "
            f"保证金或担保 {_money(flow['margin_collateral_cny'])} · 资金峰值 {_money(flow['peak_liquidity_cny'])}")


def _model_examples(pilot, key):
    flows = pilot['metrics'][key]['model_cashflows']
    if not flows:
        return []
    worst_cash = min(flows, key=lambda sid: (flows[sid]['enterprise_cashflow_cny'], sid))
    worst_liquidity = min(flows, key=lambda sid: (-flows[sid]['peak_liquidity_cny'], sid))
    if worst_cash == worst_liquidity:
        labels = {worst_cash: '模型情景 · 商品净支出和资金占用最高'}
    else:
        labels = {worst_cash: '模型情景 · 商品净支出最高', worst_liquidity: '模型情景 · 资金占用最高'}
    paths = {row['scenario_id']: row for row in pilot['model_paths'] if row['scenario_id'] in labels}
    return [{**paths[sid], 'display_label': label, 'exercise_price_path': [
        {'date': day, 'future_cny_per_tonne': price}
        for day, price in zip(pilot['dates'], paths[sid]['future_path_cny_per_tonne'], strict=True)]}
        for sid, label in labels.items()]


def _issues(reasons):
    return '；'.join(ISSUES.get(reason, reason) for reason in reasons)


def _show_candidates(result, say):
    say('\n报价与数量筛选')
    for product, entry in result.get('candidate_catalog', {}).items():
        for offer in entry['offers']:
            say(f"{_name(product)}｜{offer['offer_id']}｜通过｜最多 {offer['max_quantity_tonnes']:g} 吨")
            _show_limits(offer, result, say)
    for row in result.get('rejected_offer_limits', ()):
        say(f"{_name(row['product'])}｜{row['offer_id']}｜数量或资金上限不足一手")
        _show_limits(row, result, say)
    for product, reason in result.get('excluded_products', {}).items():
        say(f'{_name(product)}｜未进入候选｜{reason}')
    if pilot := _completed_pilot(result):
        say('逐方案：数量 · 固定压力筛选 · 模型资金峰值 P95')
        for key, row in pilot['metrics'].items():
            reason = '通过' if row['eligible'] else _issues(row['issues']) or '停估'
            say(f"{_pilot_pick(pilot, key)}｜{reason}｜{_money(row.get('p95_peak_liquidity_cny'))}｜{key}")
            if not row['eligible'] and row.get('fixed_cashflows'):
                peak = max(flow['peak_liquidity_cny'] for flow in row['fixed_cashflows'].values())
                say(f"  固定压力资金需求 {_money(peak)} · 资金预算 {_money(result['assumptions']['liquidity_budget_cny'])}")
    say('合约审查采用的提案（每类产品一份，按固定压力校验）')
    for key, row in result.get('comparisons', {}).items():
        outcome = '通过' if row['eligible'] else _issues(row['issues']) or '停估'
        say(f"{_name(key)} {row['quantity_tonnes']:g} 吨｜{outcome}")
        peak = row.get('fixed_peak_liquidity_cny', row.get('metrics', {}).get('peak_liquidity_cny'))
        if peak is not None:
            say(f"  固定压力资金需求 {_money(peak)} · 资金预算 {_money(result['assumptions']['liquidity_budget_cny'])}")


def _show_limits(offer, result, say):
    limits = offer['limits_tonnes']
    labels = {**CAP_LABELS, 'liquidity_budget': '资金预算限制为'}
    say('  ' + ' · '.join(f'{labels.get(key, key)} {size:g} 吨' for key, size in limits.items()))
    rate = result.get('stress_liquidity_per_tonne_by_offer', {}).get(offer['offer_id'])
    if rate is not None:
        say(f"  每吨压力资金 {_money(rate, '元/吨')} · 资金预算 {_money(result['assumptions']['liquidity_budget_cny'])}")


def _show_review(result, say):
    review, contract = result.get('review') or {}, result.get('contract') or {}
    say(f"\n合约审查：{VERDICTS.get(review.get('verdict'), '未完成')}")
    if review:
        say(f"选择 {_name(review['candidate_id'])}｜对比 {_name(review['comparison_id'])}")
        say(f"审查理由：{review['reason']}")
        if review.get('remaining_risk'):
            say(f"剩余风险：{review['remaining_risk']}")
        if review.get('quote_tradeoff'):
            say(f"报价取舍：{review['quote_tradeoff']}")
        if review.get('code_reference_check') == 'PASSED':
            say('引用指标已通过代码核对。')
        _show_terms(review.get('reviewed_terms', {}), say)
        for cid, row in review.get('evidence', {}).items():
            say(f"  {_name(cid)}｜上涨现金流改善 {_money(row.get('UP_cashflow_improvement_cny'))} · "
                f"下跌现金流改善 {_money(row.get('DOWN_cashflow_improvement_cny'))} · "
                f"资金峰值 {_money(row.get('peak_liquidity_cny'))}")
    if issues := _issues(result.get('issues', ())):
        say(f'原因：{issues}')
    if contract:
        say(f"定价方法：{contract.get('pricing_model_name', '缺数')}")
        chosen = result.get('comparisons', {}).get(contract.get('candidate_id'), {})
        costs, pricing = chosen.get('cost_basis', {}), chosen.get('pricing', {})
        say(f"合约成本：权利金 {_money(costs.get('premium_paid_cny'))} · 手续费 {_money(costs.get('fee_cny'))} · "
            f"资金成本 {_money(costs.get('funding_cost_cny'))}")
        if pricing.get('model_price_per_tonne') is not None:
            say(f"理论估值 {_money(pricing['model_price_per_tonne'], '元/吨')} · "
                f"独立复核 {_money(pricing.get('independent_price_per_tonne'), '元/吨')}")
        for key, metric in result.get('greeks', {}).get('metrics', {}).items():
            label, _, unit = GREEK_LABELS[key]
            value = metric['position']
            say(f"  {label} {_money(value, unit) if value is not None else GREEK_STATUS_LABELS[metric['status']]}")
        for sid, row in result.get('replay', {}).get('scenarios', {}).items():
            label = REPLAY_SCENARIO_NAMES.get(sid, sid)
            if row['status'] == 'COMPLETE':
                say(f"回放 {label}｜{len(row['days'])} 个观测点已对账｜净改善 {_money(row['net_improvement_cny'])}")
            else:
                say(f"回放 {label}｜停估 · {row['issue']}")
