"""Chinese, test-only PowerShell presentation for the Derivative simulation."""

from __future__ import annotations

from typing import TextIO


STAGE_NAMES = {
    'CONFIG': '读取模型配置',
    'ASSUMPTIONS': '生成并冻结企业假设',
    'EXPOSURE': '核定价格风险敞口',
    'CANDIDATES': '提出并核验合约条款',
    'PRICING': '期权定价与独立复核',
    'EVALUATION': '比较情景结果与资金需求',
    'SELECTION': '选择方案并检查理由',
    'OUTPUT': '保存测试结果',
}
STATUS_NAMES = {'START': '进行中', 'DONE': '完成', 'STOPPED': '停估'}
ISSUE_NAMES = {
    'no_eligible_candidate': '没有通过约束的候选合约',
    'checked_option_required': '没有通过独立复核的期权候选',
    'checked_collar_required': '场外领口未通过条款或独立定价复核',
    'collar_quote_source_or_permission_invalid': '场外领口测试报价的来源、许可或到期日不匹配',
    'two_economically_different_candidates_required': '缺少两个条款有效且经济上不同的合约提案',
    'liquidity_budget_exceeded': '情景资金峰值超过预算',
    'margin_budget_exceeded': '初始保证金超过预算',
    'premium_budget_exceeded': '权利金超过预算',
    'no_valid_comparison_peer': '缺少可比较的方案或基线',
    'selection_response_invalid': '模型的最终选择未通过格式校验',
    'config_missing': '请在项目根目录 .env 配置模型和 API key',
    'provider_request_failed': '模型服务请求失败；请检查网络、模型和服务地址',
    'output_write_failed': '文件写入失败；请检查路径和磁盘权限',
    'assumption validation failed after one revision': '企业假设两次未通过字段或敞口校验',
    'candidate proposal failed after one revision': '合约提案两次未通过格式校验',
    'ASSUMPTIONS response failed validation after bounded revision': '企业假设响应格式未通过校验',
    'CANDIDATES response failed validation after bounded revision': '合约提案响应格式未通过校验',
    'SELECTION response failed validation after bounded revision': '最终选择响应格式未通过校验',
}
PRODUCT_NAMES = {'AMERICAN_CALL': '美式看涨期权', 'FUTURE': '期货',
                 'OTC_COLLAR': '场外领口期权（买入看涨、卖出看跌）'}


def _amount(value: object) -> str:
    return f'{value:,.2f} 元' if isinstance(value, (int, float)) else '未计算'


def _issue(code: str) -> str:
    return ISSUE_NAMES.get(code, f'{code}（详见 JSON）')


def render_summary(result: dict, output_path: str) -> str:
    lines = ['', '=' * 42,
             '运行结果：' + ('测试完成' if result.get('status') == 'TEST_COMPLETE' else '本轮停估'),
             '说明：以下均为合成行情与 AI 企业假设，不代表真实交易。']
    selection = result.get('selection') or {}
    selected_id = selection.get('candidate_id') if selection.get('accepted') else None
    choice_label = '最终选择' if result.get('status') == 'TEST_COMPLETE' else '暂定选择（整轮停估）'
    candidates = {item['candidate_id']: item for item in result.get('candidates', [])}
    all_values = {item['candidate_id']: item for item in result.get('option_values', [])}
    evaluations = result.get('evaluations') or {}
    evaluated = evaluations.get('candidates') or {}
    if selected_id == 'BASELINE':
        lines.append(choice_label + '：不新增衍生品（基线）')
    elif selected_id in candidates:
        item = candidates[selected_id]
        terms = item.get('terms') or {}
        detail = f"{PRODUCT_NAMES.get(item.get('product'), item.get('product'))}，{terms.get('quantity_tonnes')} 吨，{terms.get('contract_month')}"
        if terms.get('strike_cny_per_tonne') is not None:
            detail += f"，执行价 {_amount(terms['strike_cny_per_tonne'])}/吨"
        if item.get('product') == 'OTC_COLLAR':
            detail += (f"，看涨执行价 {_amount(terms['call_strike_cny_per_tonne'])}/吨"
                       f"，看跌执行价 {_amount(terms['put_strike_cny_per_tonne'])}/吨")
        lines.append(choice_label + '：' + detail)
        option = all_values.get(selected_id)
        if option and option.get('status') == 'TEST_CHECKED':
            lines.append('模型理论价：' + _amount(option.get('model_price_per_tonne')) + '/吨')
            independent = option.get('independent_fd_price_per_tonne')
            if independent is None:
                independent = option.get('independent_quadrature_price_per_tonne')
            lines.append('独立复核价：' + _amount(independent) + '/吨')
            premium_label = ('合成报价的净权利金：' if item.get('product') == 'OTC_COLLAR'
                             else '合成报价的权利金总额：')
            lines.append(premium_label + _amount(option.get('premium_paid_cny')))
        scenario_results = evaluated.get(selected_id, {}).get('scenarios') or {}
        if scenario_results:
            peak = max(row['peak_liquidity_cny'] for row in scenario_results.values())
            lines.append('情景资金峰值：' + _amount(peak))
            for sid in ('UP', 'DOWN'):
                baseline = evaluations.get('baseline', {}).get(sid)
                row = scenario_results.get(sid)
                if row and isinstance(baseline, (int, float)):
                    delta = row['enterprise_cashflow_cny'] - baseline
                    lines.append(f'{"价格上涨" if sid == "UP" else "价格下跌"}时，相对不新增衍生品：{_amount(delta)}')
    if selection.get('accepted'):
        lines.append('选择依据：已核对模型引用的代码指标；完整理由见 JSON。')
    for cid, row in evaluated.items():
        if not row.get('eligible') or cid == selected_id:
            continue
        item = candidates.get(cid, {})
        name = PRODUCT_NAMES.get(item.get('product'), item.get('product', '未知结构'))
        detail = f'已比较候选 {cid}：{name}'
        option = all_values.get(cid)
        if option and option.get('status') == 'TEST_CHECKED':
            detail += '；理论净价 ' + _amount(option.get('model_price_per_tonne')) + '/吨'
            detail += '；合成净权利金 ' + _amount(option.get('premium_paid_cny'))
        scenarios = row.get('scenarios') or {}
        if scenarios:
            detail += '；情景资金峰值 ' + _amount(max(s['peak_liquidity_cny']
                                                  for s in scenarios.values()))
        lines.append(detail)
    excluded = [(cid, value.get('issues', [])) for cid, value in evaluated.items()
                if not value.get('eligible')]
    for cid, reasons in excluded:
        lines.append(f'未入选候选 {cid}：' + '；'.join(_issue(x) for x in reasons))
    for reason in result.get('issues', []):
        lines.append('停估原因：' + _issue(reason))
    draft = result.get('test_contract_draft')
    lines.append('测试草案：' + ('已生成，仅供测试' if draft and result.get('status') == 'TEST_COMPLETE'
                              else '已生成，但本轮停估' if draft else '未生成'))
    collar_drafts = result.get('candidate_contract_drafts') or []
    if collar_drafts:
        lines.append(f'领口候选草案：已生成 {len(collar_drafts)} 份，含未入选方案；仅供测试，详见 JSON。')
    lines.append('正式交接：停估（测试结果不可当作真实企业建议）')
    lines.append('完整 JSON：' + output_path)
    lines.append('=' * 42)
    return '\n'.join(lines)


class TerminalProgress:
    def __init__(self, stream: TextIO):
        self.stream = stream
        self.current_stage: str | None = None

    def begin(self) -> None:
        print('=' * 42, file=self.stream, flush=True)
        print('Derivative 仿真运行｜合成数据测试', file=self.stream, flush=True)
        print('=' * 42, file=self.stream, flush=True)

    def update(self, stage: str, status: str, detail: str | None = None) -> None:
        if status == 'START':
            self.current_stage = stage
        message = f'[{STATUS_NAMES.get(status, status)}] {STAGE_NAMES.get(stage, stage)}'
        if detail:
            message += f'：{detail}'
        print(message, file=self.stream, flush=True)

    def stop(self, reason: str) -> None:
        self.update(self.current_stage or 'OUTPUT', 'STOPPED', _issue(reason))

    def finish(self, result: dict, output_path: str) -> None:
        print(render_summary(result, output_path), file=self.stream, flush=True)
