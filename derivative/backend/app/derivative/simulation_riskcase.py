"""Read the local RiskCase market exports and build a source-traceable test case."""

from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
from io import BytesIO
import math
from pathlib import Path
from statistics import fmean, pstdev
from xml.etree import ElementTree as ET
from zipfile import ZipFile


SOURCE_DIR = Path('01_原始资料') / '行情数据'
SPOT_FILE = '碳酸锂现货（电池级）_隆众咨询_中国-四川市场-市场价(主流价)_2026-11-09.xlsx'
FUTURE_FILE = 'LC.GFE_日行情_主力连续_2023-07-21_2026-11-09_2026_11_09.xlsx'
RATES_FILE = '宏观_LPR-SHIBOR-CNY-国债_2021-01-01_2026_11-10_2026-11-10.xlsx'
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'


def _read_sheet(root, name):
    path = root / SOURCE_DIR / name
    raw = path.read_bytes()
    with ZipFile(BytesIO(raw)) as book:
        strings = [''.join(text.text or '' for text in row.iter(NS + 't')) for row in
                   ET.fromstring(book.read('xl/sharedStrings.xml'))] if 'xl/sharedStrings.xml' in book.namelist() else []
        rows = []
        for row in ET.fromstring(book.read('xl/worksheets/sheet1.xml')).findall(f'.//{NS}row'):
            cells = {}
            for cell in row.findall(NS + 'c'):
                column = cell.attrib['r'].rstrip('0123456789')
                value = cell.findtext(NS + 'v')
                if cell.get('t') == 's' and value is not None:
                    value = strings[int(value)]
                if cell.get('t') == 'inlineStr':
                    value = ''.join(text.text or '' for text in cell.iter(NS + 't'))
                cells[column] = value
            rows.append((row.attrib['r'], cells))
    return rows, {'file': (Path(root.name) / SOURCE_DIR / name).as_posix(), 'sheet_index': 1,
                  'sha256': sha256(raw).hexdigest(), 'scope': 'LOCAL_RESEARCH_SIMULATION'}


def _date(token):
    if not token:
        return None
    try:
        if token.isdecimal() and 40000 < int(token) < 48000:
            return date(1899, 12, 30) + timedelta(days=int(token))
        return date.fromisoformat(token[:10].replace('/', '-'))
    except ValueError:
        return None


def _series(rows, date_col, value_col):
    result = {}
    for row, cells in rows:
        day, raw = _date(cells.get(date_col)), cells.get(value_col)
        if day is None or raw in (None, ''):
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if day in result or not math.isfinite(value) or value <= 0:
            raise ValueError(f'行情数据重复或无效：{day} {value_col}{row}')
        result[day] = (value, f'{value_col}{row}')
    return result


def _at(series, day, source, label):
    if day not in series:
        raise ValueError(f'缺少估值日 {day} 的{label}，请核对 RiskCase 行情文件')
    value, cell = series[day]
    return {**source, 'field': label, 'date': day.isoformat(), 'cell': cell,
            'value': value, 'classification': 'OBSERVED_MARKET_PROXY'}


def _fit_garch(returns):
    """Variance-targeted, zero-mean GARCH(1,1) fitted by a fixed QML grid."""
    seed_variance = fmean(value * value for value in returns)
    if seed_variance <= 0:
        raise ValueError('历史收益率方差为零')
    best = None
    for alpha in (0.015, 0.03, 0.05, 0.075, 0.10, 0.15, 0.20, 0.25):
        for beta in (0.50, 0.65, 0.75, 0.80, 0.85, 0.88, 0.90, 0.93, 0.95, 0.965, 0.975):
            if alpha + beta >= 0.995:
                continue
            omega = seed_variance * (1 - alpha - beta)
            variance = seed_variance
            likelihood = 0.0
            residuals = []
            for value in returns:
                squared = value * value
                likelihood += math.log(variance) + squared / variance
                residuals.append(value / math.sqrt(variance))
                variance = omega + alpha * squared + beta * variance
            if best is None or likelihood < best[0]:
                best = (likelihood, {'omega': omega, 'alpha': alpha, 'beta': beta, 'next_variance': variance}, residuals)
    _, state, residuals = best
    center, scale = fmean(residuals), pstdev(residuals)
    return state, [(value - center) / scale for value in residuals]


def _workdays(first, last):
    return [(first + timedelta(days=offset)).isoformat() for offset in range((last - first).days + 1)
            if (first + timedelta(days=offset)).weekday() < 5]


def build_riskcase_case(template, riskcase_root, *, progress=None, garch=True):
    """Use observed values where the supplied snapshot and intended use match."""
    emit = progress or (lambda *_: None)
    case = deepcopy(template)
    if case['classification'] != 'SYNTHETIC_TEST_ONLY':
        raise ValueError('混合仿真要求独立的合成业务底稿')
    as_of = date.fromisoformat(case['as_of'])
    spot_rows, spot_source = _read_sheet(riskcase_root, SPOT_FILE)
    future_rows, future_source = _read_sheet(riskcase_root, FUTURE_FILE)
    rates_rows, rates_source = _read_sheet(riskcase_root, RATES_FILE)
    if (future_rows[0][1].get('G') != '收盘价(元)'
            or not any(row.get('B') == 'J2485774' for _, row in spot_rows)
            or not any((row.get('D'), row.get('E')) == ('SHIBOR: 1M', 'SHIBOR: 3M') for _, row in rates_rows)):
        raise ValueError('RiskCase 工作簿的现货、期货或利率列口径与已核对的来源不符')
    spot = _series(spot_rows, 'A', 'B')
    future = _series(future_rows, 'C', 'G')
    rates = {'30': _at(_series(rates_rows, 'A', 'D'), as_of, rates_source, 'SHIBOR 1个月（%）'),
             '90': _at(_series(rates_rows, 'A', 'E'), as_of, rates_source, 'SHIBOR 3个月（%）')}
    spot_obs = _at(spot, as_of, spot_source, '隆众四川电池级碳酸锂现货（元/吨）')
    future_obs = _at(future, as_of, future_source, '碳酸锂主力连续收盘价（元/吨）')
    merged = sorted(spot.keys() & future.keys())
    training = [day for day in merged if day <= as_of]
    if type(garch) is not bool:
        raise ValueError('模型开关须为布尔值')
    emit('INPUTS', 'DONE', f'已核对 {as_of} 的现货、主力连续期货与两档 SHIBOR，读取 3 份原表')

    def fit(series):
        changes = [math.log(series[right][0] / series[left][0]) for left, right in zip(training, training[1:])]
        return _fit_garch(changes)

    calibration = {'status': 'DISABLED', 'reason': '本轮关闭随机仿真'}
    if garch and len(training) < 251:
        calibration = {'status': 'UNAVAILABLE', 'reason': '同期历史不足 251 日'}
    elif garch:
        emit('CALIBRATE', 'START', f'仅用 {training[0]} 至 {training[-1]} 的同期数据估计波动率')
        try:
            spot_state, spot_residuals = fit(spot)
            future_state, future_residuals = fit(future)
        except (ArithmeticError, ValueError) as error:
            calibration = {'status': 'UNAVAILABLE', 'reason': str(error)}
        else:
            residuals = [{'date': d.isoformat(), 'spot': s, 'future': f}
                         for d, s, f in zip(training[1:], spot_residuals, future_residuals, strict=True)]
            calibration = dict(status='READY', method='GARCH_1_1_VARIANCE_TARGETED_GRID_QML',
                               start=training[0].isoformat(), end=training[-1].isoformat(), paired_residuals=residuals)
            emit('CALIBRATE', 'DONE', f'生成 {len(residuals):,} 对期现残差，仅作补充评估')
    if calibration['status'] != 'READY':
        emit('CALIBRATE', 'SKIP', calibration['reason'])
    quotes, business, market = (case[key] for key in ('quotes', 'business', 'market'))
    first, last = quotes['series']
    replay_end = date.fromisoformat(last['hedge_end'])
    replay = {day.isoformat(): {'spot': spot[day][0], 'future': future[day][0],
                               'spot_cell': spot[day][1], 'future_cell': future[day][1]}
              for day in merged if as_of < day <= replay_end}

    case.update(version='2.3', case_id='RISKCASE_YUNENG_202606', data_basis='RISKCASE_MARKET_SYNTHETIC_BUSINESS',
                label='湖南裕能研究仿真｜RiskCase 行情与合成业务台账')
    case['observed_market'] = {'snapshot_date': as_of.isoformat(), 'spot': spot_obs, 'future': future_obs,
                               'rates': rates, 'calibration': calibration, 'replay': replay}
    case['synthetic_inputs'] = {
        'business': '沿用 v2.2 的 30／40／30 吨、已有 5 吨、权利金及资金预算。库存入账和固定销售价以真实现货水平为锚，沿用原价差；未取得实际台账。',
        'sales': '参考发行注册回复中的碳酸锂价格乘以单位耗锂量结构。仿真在两个指定工作日窗口内等权平均，按碳酸锂当量全额联动。四川现货和窗口均为案例设定。',
        'procurement': '40 吨延迟采购于约定日参考模拟的 2026 年 9 月期价，剩余 30 吨补采挂钩现货；单笔点价日、价格调整与持仓成本为仿真假设。',
        'quotes': '当前估值日缺匹配的 2026 年 8／9 月逐合约报价和期权链。两个月份按主力连续收盘锚定，沿用原 0／2,000 元价差假设。期权沿用 42% 隐波和合成点差、容量、手续费、抵押及模拟结算日。',
        'stress': '沿用 v2.2 的七条假设压力路径与资金门槛。两月期货共享连续代理的百分比变动，独立月差未建模。',
        'out_of_scope': '11 月期权截面、身份待核的 LC2701–LC2708 历史和汇总财务不能提供本案例逐月报价或逐笔企业记录。研究结果采用合成头寸与报价。',
    }
    case['source_notes']['assumption_basis'] = '估值以 2026-06-22 的日线为锚。公开定价结构用于设计合成业务，逐笔日期和条款见各业务腿。'
    case['source_notes']['business_pricing_source'] = 'https://reportdocs.static.szse.cn/UpFiles/rasinfodisc1/202212/RAS_202212_00018356C6871C3FE23402A97F24E23F.pdf'
    case['source_notes']['procurement_pricing_source'] = 'https://stock.stockstar.com/dmhd/detail/2440702'
    reference = spot_obs['value']
    business['reference_spot_cny_per_tonne'] = reference
    business['batches'][0]['fixed_cost_cny_per_tonne'] = reference
    business['batches'][1]['buy_price_basis'] = last['id']
    business['batches'][2]['fixed_sales_cny_per_tonne'] = reference + 10000
    business['sale_reference_cny_per_tonne'] = reference + 10000
    term_anchor = first['forward']
    for series in quotes['series']:
        series['forward'] = future_obs['value'] + series['forward'] - term_anchor
    business['existing_futures'][0]['entry_cny_per_tonne'] = last['forward']
    near_end = date.fromisoformat(first['hedge_end'])
    early = _workdays(as_of + timedelta(days=1), near_end)
    late = _workdays(near_end + timedelta(days=1), replay_end)
    profile = business['profiles'][0]
    profile['label'] = '基准｜销售按窗口均价联动，延迟采购按期货点价'
    for sale, days in zip(profile['linked_sales'], (early, early, late), strict=True):
        sale.update(pass_through=1.0, dates=days)
    business['profiles'] = [profile]
    quotes['discount_rate_curve'] = {term: row['value'] / 100 for term, row in rates.items()}
    quotes['method'] += ' 贴现采用估值日 1 月及 3 月 SHIBOR 代理，企业融资成本仍按合成假设。'
    market['garch_enabled'] = calibration['status'] == 'READY'
    market.pop('shock_pairs', None)
    if market['garch_enabled']:
        market.update(spot_garch=spot_state, future_garch=future_state,
                      windows=[{'id': 'DECISION', 'path_seed': 701}, {'id': 'RESAMPLED_HISTORY', 'path_seed': 702}],
                      source='估值日及以前的期现残差用于风险仿真。期后行情仅作回放。')
    else:
        for field in ('spot_garch', 'future_garch', 'windows', 'path_count'):
            market.pop(field, None)
        market['source'] = calibration['reason'] + '。仅使用固定压力路径。'
    return case
