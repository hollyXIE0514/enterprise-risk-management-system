"""Terminal entry for the standalone v2 multi-batch simulation."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]
CASE = Path(__file__).resolve().parent / '湖南裕能业务原型_v2.json'
sys.path.insert(0, str(ROOT))

from backend.app.derivative.simulation_multibatch import BASELINE, PRODUCT_NAMES, run_multibatch
from backend.app.derivative.stress_comparison import OBJECTIVES
from backend.app.derivative.simulation_riskcase import build_riskcase_case
from backend.app.derivative.simulation_batch_greeks import GREEK_LABELS, GREEK_STATUS_LABELS


WINDOWS = {'INDEPENDENT_WINDOWS': '独立随机路径', 'VOLATILE_WIDE_BASIS': '高波动、弱期现联动',
           'RESAMPLED_HISTORY': '同一历史残差样本、另一组随机路径'}
STAGES = {
    'INPUTS': '读取与校验输入', 'CALIBRATE': '校准历史波动模型', 'EXPOSURE': '核定分期企业敞口',
    'PATHS': '生成模型与压力路径', 'QUOTES': '生成候选合约报价', 'RANK': '核算现金流并排序',
    'CONTRACT': '生成合约与希腊字母', 'REPLAY': '历史行情回放', 'SAVE': '保存结果与数据快照',
}
RIGHTS = {'CALL': '看涨', 'PUT': '看跌', 'FUTURE': '期货'}
PRICE_MODELS = {'GARCH_1_1_PAIRED_HISTORICAL_FHS': 'GARCH(1,1) ＋ 配对过滤历史模拟（FHS）',
                'GARCH_1_1_SYNTHETIC_SHOCK_RESAMPLING': 'GARCH(1,1) ＋ 合成冲击重采样'}


def _duration(milliseconds):
    if milliseconds < 1:
        return '少于 1 毫秒'
    if milliseconds < 1000:
        return f'{milliseconds:.0f} 毫秒'
    return f'{milliseconds / 1000:.2f} 秒'


def _progress(stage, status, detail, elapsed_ms=None):
    number = tuple(STAGES).index(stage) + 1
    state = {'START': '开始', 'DONE': '完成', 'SKIP': '跳过', 'FAILED': '停估'}[status]
    elapsed = f' · 耗时 {_duration(elapsed_ms)}' if elapsed_ms is not None else ''
    print(f'[{number}/{len(STAGES)}] {STAGES[stage]} · {state}{elapsed} · {detail}', flush=True)


def _money(amount):
    return '未计算' if amount is None else f'{amount / 10000:,.2f} 万元'


def _table(headers, rows):
    return ['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |',
            *('| ' + ' | '.join(str(cell) for cell in row) + ' |' for row in rows)]


def _date_window(dates):
    if len(dates) == 1:
        return dates[0]
    return f'{dates[0]} 至 {dates[-1]}（{len(dates)} 日）'


def _plan(row):
    if not row['legs']:
        return '不新增套保'
    legs = []
    for leg in row['legs']:
        direction = '防涨' if leg['direction'] > 0 else '防跌'
        if leg['product'] == 'FUTURE':
            direction = '买入' if leg['direction'] > 0 else '卖出'
        if leg['product'] in ('LISTED_COLLAR', 'OTC_COLLAR'):
            venue = '场外' if leg['product'] == 'OTC_COLLAR' else '场内'
            legs.append(f"{venue}{direction}领口 {leg['quantity_tonnes']} 吨（{leg['contract_month']}）")
        else:
            legs.append(f"{direction} {leg['contract_month']} {PRODUCT_NAMES[leg['product']]} {leg['quantity_tonnes']} 吨")
    return ' ＋ '.join(legs)


def _summary(result):
    inputs = result['inputs']
    data_note = ('使用 RiskCase 实际市场观测、合成业务台账和缺失报价。结果仅用于研究仿真。'
                 if 'observed_market' in inputs else '合成业务、行情、报价及资金规则。该结果仅用于仿真。')
    lines = []
    tail = inputs['policy']['tail_fraction']
    profiles = result['profiles']
    for profile_id, profile in profiles.items():
        catalog = profile['candidates']
        focus = profile.get('recommendation_id',profile['reference_id'])
        chosen = catalog[focus]
        if 'recommendation_id' in profile:
            advice = result['advice']
            lines.extend(['## 模型推荐与程序复核',f"首选 · {_plan(chosen)}",
                          "备选 · "+(_plan(catalog[advice['backup']]) if advice['backup'] else "无其他可行方案"),
                          "取舍 · "+advice['rationale'], "程序参照 · "+_plan(catalog[profile['reference_id']]),
                          advice['review'],''])
        if len(profiles) > 1:
            lines.extend([f"### {profile['label']}", ''])
        lines.extend([f'## 展示方案｜{_plan(chosen)}',
                      f"视角为{result['evaluation_protocol']['objective_label']}，未采纳，未指定会计关系。",
                      f"固定情景最差经营贡献 {_money(chosen['worst_contribution_cny'])}，"
                      f"新增资金峰值 {_money(chosen['peak_cny'])}。", ''])
        for leg in profile['comparison_contracts'][focus]['legs']:
            side, quantity = ('买入' if leg['side'] == 'LONG' else '卖出'), leg['quantity_tonnes']
            if leg['right'] == 'FUTURE':
                lines.append(f"- {side}期货 {quantity} 吨 · {leg['contract_month']} · 建仓价 {leg['entry_cny_per_tonne']:,.2f} 元/吨")
            else:
                lines.append(f"- {side}{RIGHTS[leg['right']]}期权 {quantity} 吨 · 行权价 {leg['strike_cny_per_tonne']:,.2f} 元/吨 · 到期 {leg['expiry']}")
        lines.extend(['',
                      '分期剩余敏感量（正值怕跌、负值怕涨） ' + ' / '.join(
                          f'{day} {amount:+g} 吨' for day, amount in profile['residual_tonnes'].items()),
                      '逐条移出评分后影响程序参照的情景 ' + ('、'.join(profile['sensitive_scenarios']) or '无')])
        if chosen['tail_shortfall_cny'] is not None:
            lines.append(f"最差 {tail * 100:g}% 路径平均目标缺口从 {_money(catalog[BASELINE]['tail_shortfall_cny'])} "
                         f"变为 {_money(chosen['tail_shortfall_cny'])}。")
        if chosen['review_windows']:
            lines.append('资金需复核。部分模拟路径超过新增资金预算。')
        trials = result.get('pricing_assessment', {}).get('comparisons', {}).get(profile_id, {})
        if trials:
            lines.extend(['', '### 定价模型复核', '',
                          '主估值沿用对数正态期货模型。各组匹配同期限仿真平值价格，只替换适用且通过复核的报价。曲面、因子、随机波动和跳跃参数均为研究假设。'
                          '没有同期独立期权报价，无法评价市场 RMSE。'])
            for key, title in [('OTC_COLLAR','正态 · 仅场外领口'), ('ALL_OPTIONS','正态 · 全部可对照期权'),
                               ('BLACK_SMILE','Black-76 微笑'), ('HESTON','Heston'), ('MERTON','Merton'),
                               ('BATES','Bates'), ('SCHWARTZ_SMITH','Schwartz–Smith'), ('DUPIRE','Dupire')]:
                if key not in trials:
                    continue
                item = trials[key]
                lines.append(f"- {title} · 换模 {len(item['replaced'])} 档，缺失 {len(item['unavailable'])} 档。可行 {item['eligible']} 个，新增 {len(item['added'])} 个，"
                             f"退出 {len(item['removed'])} 个，共同可行方案中 {item['changed']} 个防护名次变化。"
                             + ('有视角首选改变。' if item['switched'] else '三个视角首选不变。'))
                if item.get("barrier_check"):
                    audit = item["barrier_check"]
                    lines.append(f"  - 障碍腿改用离散积分后，两组可行方案分别为 {audit['primary_eligible']}、"
                                 f"{audit['eligible']} 个。")
            lines.append('路径估值存在抽样误差，接近限额的方案需复核。')
    model = result['market_model']
    counts = model['path_counts']
    if not counts:
        return [*lines, f"补充风险评估未运行，{model['reason']}。", data_note]
    lines.extend(['## 补充风险评估', '',
                  f"- 模型 {PRICE_MODELS[model['method']]}",
                  f"- 模拟对象 {model['targets']['spot']}及{model['targets']['futures']}。",
                  f"- 模拟期间 {model['from']} 至 {model['to']}。"])
    if calibration := model.get('calibration'):
        lines.append(f"- 校准历史 {calibration['from']} 至 {calibration['to']}，"
                     f"使用 {calibration['paired_residual_count']:,} 对期现历史残差。")
    checks = sum(count for key, count in counts.items() if key != 'DECISION')
    lines.append(f"- 生成 {counts['DECISION']:,} 条路径用于风险评估，另有 {checks:,} 条用于复测，不参与排序。"
                 f"另行计算 {len(result['stress_paths'])} 条固定压力路径。")
    return [*lines, '', f"{inputs['label']} · {data_note}", '']


def _inputs(result):
    case = result['inputs']
    policy = case['policy']
    lines = ['## 输入明细', '', f"数据版本 {case['version']} · 建仓日 {case['as_of']}",
             f"输入快照 SHA-256 {result['input_file_sha256']}", case['source_notes']['business_pattern'],
             case['source_notes']['private_actuals'], case['source_notes']['assumption_basis'],
             f"贡献目标 {_money(policy['minimum_contribution_cny'])}，权利金上限 {_money(policy['premium_budget_cny'])}，"
             f"增量资金上限 {_money(policy['incremental_liquidity_budget_cny'])}。",
             case['market']['source'], case['quotes']['method'], '']
    if 'observed_market' in case:
        observed = case['observed_market']
        calibration = observed['calibration']
        lines.extend(['### 来自 RiskCase 的市场观测', ''])
        lines.extend(_table(['市场项目', '估值日', '使用值', '原表与单元格'],
                            [(item['field'], item['date'], f"{item['value']:g}",
                              f"{Path(item['file']).name} · {item['cell']}")
                             for item in (observed['spot'], observed['future'], *observed['rates'].values())]))
        if calibration.get('paired_residuals'):
            lines.append(f"- GARCH 校准使用 {calibration['start']} 至 {calibration['end']} 的联合历史，"
                         f"共 {len(calibration['paired_residuals']):,} 对残差。")
        lines.extend(['', '### 补充的仿真假设', ''])
        lines.extend(f'- {note}' for note in case['synthetic_inputs'].values())
        lines.append('')
    lines.extend(['### 模型与预算', ''])
    market, quotes = case['market'], case['quotes']
    rules = result['evaluation_protocol']
    lines.append(f"规则 {rules['version']} · 分期上限 {rules['max_coverage']:.0%} · "
                 f"允许卖出期权 {rules['allow_short_options']} · 允许路径期权 {rules['allow_path_options']}")
    samples = (f"{market['path_count']:,} 条／{', '.join(str(w['path_seed']) for w in market['windows'])}"
               if result['market_model']['path_counts'] else '未启用')
    lines.extend(_table(['输入项目', '本轮取值', '用途'], [
        ('权利金／资金上限', f"{_money(policy['premium_budget_cny'])}／{_money(policy['incremental_liquidity_budget_cny'])}", '候选筛选'),
        ('贡献目标／尾部比例', f"{_money(policy['minimum_contribution_cny'])}／{policy['tail_fraction']:.0%}", '计算经营贡献缺口'),
        ('每组路径／随机种子', samples, '补充风险评估'),
        ('隐含波动率／融资利率', f"{quotes['implied_volatility']:.2%}／{quotes['annual_funding_rate']:.2%}", '合成期权报价及企业融资成本'),
        ('期货保证金／场外初始担保比例', f"{quotes['margin_rate']:.0%}／{quotes['otc_initial_collateral_rate']:.0%}", '压力资金占用'),
        *((f'{name} GARCH', ' / '.join(f'{key}={value:.5g}' for key, value in market[field].items()), '对应价格波动')
          for name, field in (('现货', 'spot_garch'), ('期货', 'future_garch')) if field in market and result['market_model']['path_counts']),
    ]))
    for profile in result['profiles'].values():
        lines.extend(['', f"### 业务台账｜{profile['label']}", ''])
        lines.extend(_table(['业务批次', '业务腿', '定价日或范围', '价格基准', '固定或参考金额', '价格敏感量'],
                            [(row['batch'], row['kind'], _date_window(row['dates']), row['price_basis'],
                              _money(row['fixed_cny']), f"{row['sensitivity_tonnes']:+g} 吨") for row in profile['business_legs']]))
    lines.extend(['', '### 合成报价', ''])
    for offer in result['quotes'].values():
        strike = offer.get('strike_cny_per_tonne', offer.get('entry_cny_per_tonne'))
        description = (f"- {offer['quote_id']} · {offer['venue']} · {offer['expiry']} · 建仓价或行权价 {strike:g} 元/吨 · "
                       f"净权利金 {offer['premium']:,.2f} 元/吨 · 报价容量 {offer['capacity_tonnes']} 吨")
        if 'sold_right' in offer:
            description += f" · 卖方腿 {offer['sold_right']} {offer['sold_strike']:g} 元/吨"
        if 'observation_dates' in offer:
            description += f" · 观察 {', '.join(offer['observation_dates'])}"
        if 'barrier_cny_per_tonne' in offer:
            description += f" · {offer['barrier_type']} {offer['barrier_cny_per_tonne']:g} 元/吨"
        lines.append(description)
    return lines


def _contract_output(contract):
    lines = ['', '#### 展示合约条款（仿真）', '']
    if contract['status'] == 'NO_NEW_HEDGE':
        return [*lines, '本轮展示方案为不新增套保。']
    legs = contract['legs']
    lines.extend(_table(['合同腿', '方向', '月份', '到期或平仓日', '数量', '行权或建仓价（元/吨）', '权利金（元/吨）', '估值模型'], [
        (f"{index}. {RIGHTS[leg['right']]}", '买入' if leg['side'] == 'LONG' else '卖出', leg['contract_month'],
         leg['expiry'], f"{leg['quantity_tonnes']} 吨", f"{leg.get('strike_cny_per_tonne', leg.get('entry_cny_per_tonne')):,.2f}",
         f"{leg['premium_per_tonne']:+,.2f}", leg['model']) for index, leg in enumerate(legs, 1)]))
    lines.extend(['', f"净权利金 {_money(contract['net_premium_cny'])}（正值付出、负值收取）。"
                  f"组合理论价值 {_money(contract['model_value_cny'])}，手续费 {_money(contract['fees_cny'])}。", ''])
    for index, leg in enumerate(legs, 1):
        fields = leg['valuation_inputs']
        lines.append(f"- 第 {index} 腿 · 报价 `{leg['offer_id']}` · {leg['settlement']} · "
                     f"估值期货代理 {fields['forward']:,.2f} 元/吨 · 隐波 {fields['volatility']:.2%} · 年化贴现率 {fields['annual_rate']:.3%}。")
        if 'observation_dates' in leg:
            lines.append(f"  观察日 {', '.join(leg['observation_dates'])}。")
        if 'barrier_cny_per_tonne' in leg:
            lines.append(f"  障碍水平 {leg['barrier_cny_per_tonne']:,.2f} 元/吨 · {leg['barrier_type']} · {leg['touch_rule']}。")
    lines.extend(['', '#### 希腊字母（逐腿与组合净敏感度）', '',
                  '以建仓时的新增头寸为口径。不同月份合计时，对各月因子施加同样幅度的变动。', ''])
    rows = []
    for key, (label, _, unit) in GREEK_LABELS.items():
        metrics = []
        for leg in legs:
            metric = leg['greeks'][key]
            status = GREEK_STATUS_LABELS.get(metric['status'], metric['status'])
            metrics.append(f"{metric['position']:+,.4f}（{status}）" if metric['position'] is not None else status)
        total = contract['greeks']['position'][key]['value']
        rows.append([label, *metrics, f'{total:+,.4f}' if total is not None else '停估', unit])
    lines.extend(_table(['指标', *(f'第 {index} 腿' for index in range(1, len(legs) + 1)), '组合合计', '单位'], rows))
    return lines


def _replay_output(replay, all_days):
    lines = ['', '#### 历史行情回放（估值日后行情）', '']
    if replay['status'] != 'COMPLETE':
        return [*lines, f"期现共同观测缺少 {', '.join(replay['missing_dates'])}，本轮回放停估。"]
    daily = replay['daily']
    lines.extend([f"使用 {replay['from']} 至 {replay['to']} 的真实四川现货和主力连续变动，共 {len(daily)} 个观测日。"
                  '沿用事前冻结的合成企业台账与逐月报价。', '',
                  f"不新增套保贡献 {_money(replay['baseline_contribution_cny'])}，"
                  f"展示方案回放贡献 {_money(replay['adopted_contribution_cny'])}，"
                  f"增量净损益 {_money(replay['incremental_net_pnl_cny'])}，资金峰值 {_money(replay['peak_liquidity_cny'])}。", ''])
    if replay['settlements']:
        lines.extend(_table(['报价编号', '结算日', '结算价代理（元/吨）', '衍生品总损益', '净权利金', '费用', '融资成本', '净损益'], [
            (row['offer_id'], row['date'], f"{row['settlement_proxy_cny_per_tonne']:,.2f}",
             *(_money(row[key]) for key in ('gross_pnl_cny', 'premium_cny', 'fees_cny', 'funding_cny', 'net_pnl_cny')))
            for row in replay['settlements']]))
        lines.append('')
    peak = max(daily, key=lambda row: row['liquidity_cny'])
    show_days = daily if all_days else [row for row in daily if row['date'] in {daily[0]['date'], peak['date'], daily[-1]['date']}]
    lines.append('逐日明细' if all_days else '建仓日、资金峰值日和最后回放日（完整日表见选品说明）')
    lines.extend(_table(['日期', '真实现货（元/吨）', '真实主力连续（元/吨）', '当日衍生品净变化', '累计净损益', '资金占用'], [
        (row['date'], f"{row['observed_spot_cny_per_tonne']:,.2f}", f"{row['observed_continuous_cny_per_tonne']:,.2f}",
         *(_money(row[k]) for k in ('incremental_net_cashflow_cny', 'cumulative_incremental_net_pnl_cny', 'liquidity_cny')))
        for row in show_days]))
    return lines


def _candidate_comparison(result):
    lines = ['## 候选对比', '']
    for profile in result['profiles'].values():
        lines.extend([f"### {profile['label']}", ''])
        rows = []
        for key in profile['comparison_ids']:
            row = profile['candidates'][key]
            labels = [OBJECTIVES[name] for name, k in profile['perspectives'].items() if k == key]
            if key==profile.get("recommendation_id"):
                labels.append("模型推荐")
            if key==profile.get("backup_id"):
                labels.append("模型备选")
            if key == BASELINE:
                labels.append('比较基准')
            frequency = row['liquidity_over_budget_frequency']
            rows.append(('、'.join(labels) or '敏感性对照', _plan(row), _money(row['worst_contribution_cny']),
                         _money(row['net_paid_premium_budget_cny']), _money(row['peak_cny']),
                         _money(row['tail_shortfall_cny']), _money(row['p95_liquidity_cny']),
                         '未计算' if frequency is None else f'{frequency:.1%}',
                         '需复核' if row['review_windows'] else '—'))
        lines.extend(_table(['视角', '方案', '最差贡献', '权利金占用', '压力资金峰值', '尾部缺口',
                             '资金 P95', '模拟超限频率', '资金提示'], rows))
        lines.append('')
    return lines


def _outputs(result, *, all_days=False):
    lines = ['## 输出明细', '',
             '防护视角依次比较最大亏损、极端组平均亏损、复杂度和平价成本。金额按分比较。',
             '资金和权利金视角仅比较最差贡献优于基准的方案。缺少改善时保留基准。',
             '仅作仿真比较，随机仿真和期后回放不参与基础排序。',
             '资金硬门槛按固定压力路径检查。模型资金超限频率用于展示超过同一预算的路径占比。',
             '场内外产品共用统一的资格门槛和排名规则。',
             '业务贡献仅含所列销售、锂源成本及套保损益。资金风险以新增衍生品为口径，按同日合计，未假设跨头寸资金抵销。']
    for profile in result['profiles'].values():
        catalog = profile['candidates']
        ranking = profile['ranking']
        chosen = profile.get('recommendation_id',profile['reference_id'])
        lines.extend(['', f"### {profile['label']}", '',
                      f"共 {len(catalog)} 个方案，{len(ranking)} 个通过仿真门槛，均含不新增套保。"])
        lines.extend(_contract_output(profile['comparison_contracts'][chosen]))
        selected = catalog[chosen]
        if selected['p95_liquidity_cny'] is not None:
            lines.append(f"展示方案资金 P95 {_money(selected['p95_liquidity_cny'])}，"
                         f"模型资金超限频率 {selected['liquidity_over_budget_frequency']:.1%}。")
        for move in profile['quantity_sensitivity'][chosen]:
            lines.append(f"- {move['series']} 改为 {move['tonnes']} 吨，最差贡献 {_money(move['worst_cny'])}，"
                         f"资金峰值 {_money(move['peak_cny'])}，{'超限' if move['issues'] else '通过'}。")
        lines.extend(['', '固定压力下的业务贡献及新增资金峰值', '',
                      '| 压力情景 | 不新增套保贡献 | 展示方案贡献 | 展示方案资金峰值 |', '| --- | ---: | ---: | ---: |'])
        for key, baseline in profile['stress_baseline'].items():
            row = catalog[chosen]
            lines.append(f"| {key} | {_money(baseline)} | {_money(row['stress_contributions_cny'][key])} | "
                         f"{_money(row['stress_peak_liquidity_cny'][key])} |")
        if profile['holdouts']:
            lines.extend(['', '保留原方案的随机复测', ''])
        for window, checks in profile['holdouts'].items():
            baseline = checks[BASELINE]['tail_shortfall_cny']
            lines.append(f"- {WINDOWS.get(window, window)} · 不新增套保尾部缺口 {_money(baseline)} · "
                         f"展示方案 {_money(checks[chosen]['tail_shortfall_cny'])} · "
                         f"展示方案模型资金超限 {checks[chosen]['liquidity_over_budget_frequency']:.1%}。")
        if replay := profile.get('replays',{}).get(chosen,profile.get('historical_proxy_replay')):
            lines.extend(_replay_output(replay, all_days))
    return lines


def show_detail_choice(inputs, comparison, *, ask=input, say=print):
    while True:
        try:
            choice = ask('\n查看本轮明细？1 输入数据，2 候选对比，0 结束：').strip()
        except (EOFError, KeyboardInterrupt):
            return
        if choice == '1':
            say(inputs)
        elif choice == '2':
            say(comparison)
        elif choice == '0':
            return
        else:
            say('请输入 0、1 或 2。')


def _run_record(case, output, input_hash, timings, elapsed_ms):
    observed = case.get('observed_market')
    files = {}
    if observed:
        files = {row['file']: row['sha256']
                 for row in (observed['spot'], observed['future'], *observed['rates'].values())}
    return {'run_id': output.name, 'mode': 'RECOMPUTE_FROM_INPUTS', 'output_dir': str(output),
            'elapsed_ms': elapsed_ms, 'input_snapshot_sha256': input_hash, 'case_template': CASE.name,
            'source_workbooks': [{'file': file, 'sha256': digest} for file, digest in files.items()],
            'stages': timings}


def _execution_summary(record):
    lines = ['', '## 本轮运行记录', '', f"运行编号 {record['run_id']}",
             f"运行方式 从本轮输入重新计算 · 总耗时 {_duration(record['elapsed_ms'])}",
             f"业务底稿 {record['case_template']}", f"结果目录 {record['output_dir']}"]
    if record['source_workbooks']:
        lines.append('本轮读取的 RiskCase 原表')
        lines.extend(f"- {Path(row['file']).name}" for row in record['source_workbooks'])
    return '\n'.join(lines)


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='湖南裕能业务原型多批次仿真')
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--details', choices=('input', 'output', 'all'))
    parser.add_argument('--online', action='store_true')
    parser.add_argument('--riskcase', action='store_true', help='使用 RiskCase 市场行情和合成业务台账')
    parser.add_argument('--no-garch', action='store_true', help='仅做确定性评价和可用的历史回放')
    parser.add_argument('--objective', choices=OBJECTIVES, default='compare')
    parser.add_argument('--max-coverage', type=float, default=1.0)
    parser.add_argument('--no-short-options', action='store_true')
    parser.add_argument('--no-path-options', action='store_true')
    parser.add_argument('--premium-budget', type=float)
    parser.add_argument('--liquidity-budget', type=float)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.parent != (ROOT / 'runtime').resolve() or output.exists():
        print('请使用项目 runtime 下尚不存在的结果目录。')
        return 2
    stage = 'INPUTS'
    started = perf_counter()
    stage_start, timings = {}, []

    def emit(name, status, detail, *, show=True):
        nonlocal stage
        stage = name
        now = perf_counter()
        elapsed_ms = None
        if status == 'START':
            stage_start[name] = now
        else:
            if name in stage_start:
                elapsed_ms = (now - stage_start[name]) * 1000
            timings.append({'stage': name, 'label': STAGES[name], 'status': status,
                            'elapsed_ms': elapsed_ms, 'detail': detail})
        if show:
            _progress(name, status, detail, elapsed_ms)
        return elapsed_ms

    try:
        emit('INPUTS', 'START', '读取仿真业务底稿及所需市场原表')
        snapshot = CASE.read_bytes()
        case = json.loads(snapshot)
        case['policy'].update(objective=args.objective, max_coverage=args.max_coverage,
                              allow_short_options=not args.no_short_options, allow_path_options=not args.no_path_options)
        if args.premium_budget is not None:
            case['policy']['premium_budget_cny'] = args.premium_budget
        if args.liquidity_budget is not None:
            case['policy']['incremental_liquidity_budget_cny'] = args.liquidity_budget
        case['market']['garch_enabled'] = not args.no_garch
        if args.riskcase:
            case = build_riskcase_case(case, ROOT / 'RiskCase_data', progress=emit, garch=not args.no_garch)
        else:
            emit('INPUTS', 'DONE', f"已读取 {case['as_of']} 的纯仿真底稿")
            emit('CALIBRATE', 'SKIP', '本轮关闭随机仿真' if args.no_garch else '旧案例直接使用档案的合成波动参数')
        snapshot = (json.dumps(case, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')
        advisor = None
        if args.online:
            if not args.riskcase:
                raise ValueError("在线模式仅支持湖南裕能多方案仿真")
            sys.path.insert(0,str(ROOT.parent))
            sys.path.insert(0,str(ROOT.parent/"riskcase/riskcase-app"))
            from src.lib.workbench_analysis import analyze
            from simulation.prepare import frozen_riskcase
            from simulation.online import Session
            from backend.app.derivative.portfolio_ai import Advisor
            advisor = Advisor(Session())

            def assess(legs, residual, existing, policy):
                advisor.result["riskcase"] = analyze(advisor.session, frozen_riskcase(), legs, residual, existing, policy)

        result = run_multibatch(case, progress=emit, advisor=advisor,
                                assess=assess if advisor else None)
        if not args.riskcase:
            emit('REPLAY', 'SKIP', '旧案例没有 RiskCase 历史代理行情')
        emit('SAVE', 'START', '生成合约明细、日表、选品说明和输入快照')
        result['input_file_sha256'] = sha256(snapshot).hexdigest()
        summary = '\n'.join(_summary(result))
        inputs = '\n'.join(_inputs(result))
        outputs = '\n'.join(_outputs(result, all_days=True))
        comparison = '\n'.join(_candidate_comparison(result))
        serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        output.mkdir(parents=True, exist_ok=False)
        (output / '输入快照.json').write_bytes(snapshot)
        (output / '选品说明.md').write_text(f'{summary}\n{outputs}\n\n{comparison}\n{inputs}\n', encoding='utf-8')
        (output / '计算结果.json').write_text(serialized, encoding='utf-8')
        saved = f'已写入 {output}'
        elapsed = emit('SAVE', 'DONE', saved, show=False)
        record = _run_record(case, output, result['input_file_sha256'], timings, (perf_counter() - started) * 1000)
        (output / '运行记录.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        emit(stage, 'FAILED', f'{type(error).__name__}：{error}')
        return 1
    _progress('SAVE', 'DONE', saved, elapsed)
    print(summary)
    print(comparison)
    print(outputs if args.details in ('output', 'all') else '\n'.join(_outputs(result)))
    print(_execution_summary(record))
    if args.details in ('input', 'all'):
        print(inputs)
    if not args.details and sys.stdin.isatty() and sys.stdout.isatty():
        show_detail_choice(inputs, comparison)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
