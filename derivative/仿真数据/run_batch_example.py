"""Command line for the LLM-led synthetic procurement example."""

import argparse
from datetime import date, timedelta
import json
import re
import sys
from pathlib import Path
from threading import Event, Thread
from time import monotonic


ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from backend.app.derivative.llm_config import load_llm_config
from backend.app.derivative.simulation_batch_agent import run_batch_agent
from backend.app.derivative.simulation_batch_example import render_example_contract
from backend.app.derivative.simulation_llm import OpenAiSimulationPort
from backend.app.derivative.simulation_transparency import show_batch_result


STAGES = {'BATCH_PROPOSALS': 'LLM 设计合约与定价方案', 'BATCH_SELECTION': 'LLM 比较方案并审查合约'}
STATUSES = {'START': '进行中', 'DONE': '完成', 'STOPPED': '停估'}
CALENDAR_SHIFT = timedelta(weeks=-208)
ARCHIVED_BUSINESS_DATE = re.compile(
    r'(?<!\d)20(?:29|30)-\d{2}(?:-\d{2})?(?!\d)'
    r'|(?<=_)20(?:29|30)(?:\d{4}|\d{2})(?![A-Za-z0-9])'
)


def show_progress(stage, status, detail=None):
    line = f'[{STATUSES[status]}] {STAGES.get(stage, stage)}'
    print(line + (f' · {detail}' if detail else ''), flush=True)


class ProgressModelPort(OpenAiSimulationPort):
    def complete_json(self, stage, payload):
        done = Event()
        start = monotonic()

        def report_wait():
            while not done.wait(5):
                show_progress(stage, 'START', f'等待模型响应，已用时 {monotonic() - start:.0f} 秒')

        heartbeat = Thread(target=report_wait, daemon=True)
        heartbeat.start()
        try:
            response = super().complete_json(stage, payload)
        finally:
            done.set()
            heartbeat.join()
        show_progress(stage, 'START', f'收到模型响应（{monotonic() - start:.1f} 秒），正在校验')
        return response


def check_repeatability(runtime: Path, result: dict) -> dict:
    """Compare against prior successful runs without reusing a model response."""
    llm = result['llm']
    current = result['contract']
    choices = []
    for path in sorted(runtime.glob('示例合约_*/计算结果.json')):
        try:
            previous = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if (not isinstance(previous, dict) or previous.get('status') != 'EXAMPLE_COMPLETE'
                or previous.get('input_hash') != result['input_hash']):
            continue
        previous_llm = previous.get('llm') or {}
        if not isinstance(previous_llm, dict) or any(previous_llm.get(key) != llm.get(key) for key in
                                                   ('model', 'prompt_version', 'thinking_mode')):
            continue
        previous_contract = previous.get('contract')
        if isinstance(previous_contract, dict) and previous_contract.get('pricing_model_id'):
            choices.append({'run': path.parent.name, 'product': previous_contract.get('product'),
                            'pricing_model_id': previous_contract['pricing_model_id']})
    differences = [x for x in choices if (x['product'], x['pricing_model_id']) !=
                   (current['product'], current['pricing_model_id'])]
    status = 'DIFFERENT' if differences else 'MATCHED' if choices else 'FIRST_RUN'
    return {'status': status, 'prior_run_count': len(choices), 'differences': differences}


def _shift_date(match: re.Match) -> str:
    token = match[0]
    compact = '-' not in token
    month_only = len(token) in (6, 7)
    if month_only:
        token += '01' if compact else '-01'
    relocated = (date.fromisoformat(token) + CALENDAR_SHIFT).isoformat()
    if month_only:
        relocated = relocated[:7]
    return relocated.replace('-', '') if compact else relocated


def read_dated_fixture(path: Path) -> dict:
    """Load a frozen synthetic fixture on the terminal's 2026 calendar."""
    raw = path.read_text(encoding='utf-8')
    original = json.loads(raw)
    if not isinstance(original, dict):
        raise ValueError('仿真输入必须是 JSON 对象')
    manifest = original.get('manifest')
    fallback_classification = manifest.get('classification') if isinstance(manifest, dict) else None
    if original.get('classification', fallback_classification) != 'SYNTHETIC_TEST_ONLY':
        raise ValueError('只有合成输入可以平移日历')
    return json.loads(ARCHIVED_BUSINESS_DATE.sub(_shift_date, raw))


def read_market_risk_inputs(path: Path) -> tuple[dict | None, str | None]:
    try:
        return read_dated_fixture(path), None
    except (OSError, ValueError) as error:
        return None, f'模型输入读取失败（{type(error).__name__}）'


def main() -> int:
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='运行单批采购的 LLM 衍生品仿真')
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--quantity', type=int, help='目标覆盖量（吨）')
    parser.add_argument('--premium-budget', type=float, help='权利金预算（元）')
    parser.add_argument('--liquidity-budget', type=float, help='流动性预算（元）')
    parser.add_argument('--market-risk-pilot', action='store_true', help='运行 GARCH＋FHS 仿真选品对照')
    args = parser.parse_args()
    output = args.output_dir.resolve()
    runtime = (ROOT / 'runtime').resolve()
    if output.parent != runtime or output.exists():
        print('请使用项目 runtime 下尚不存在的结果目录。')
        return 2

    show_progress('读取模型配置', 'START')
    try:
        from openai import APIError, OpenAI
        config = load_llm_config(ROOT)
    except ImportError:
        show_progress('读取模型配置', 'STOPPED', '当前 Python 缺少 openai 依赖')
        return 2
    except (ValueError, OSError):
        show_progress('读取模型配置', 'STOPPED', '请检查项目根目录 .env 中的模型、密钥和服务地址')
        return 2
    show_progress('读取模型配置', 'DONE', f'模型 {config.model}')
    show_progress('读取仿真数据', 'START')
    try:
        base = read_dated_fixture(DATA / '单企业业务基线.json')
        spec = read_dated_fixture(DATA / '单批看涨示例输入_v1.json')
        pilot_inputs, pilot_issue = (None, None)
        if args.market_risk_pilot:
            pilot_inputs, pilot_issue = read_market_risk_inputs(DATA / 'lithium_carbonate_market_risk_pilot_v1.json')
        show_progress('读取仿真数据', 'DONE', f"合成估值日 {base['manifest']['as_of'][:10]} → 点价日 {spec['batch']['pricing_date']}")
        options = {'api_key': config.api_key}
        if config.base_url:
            options['base_url'] = config.base_url
        port = ProgressModelPort(OpenAI(**options), config.model, temperature=0)
        if port.thinking_mode == 'disabled':
            show_progress('模型调用设置', 'DONE', '思考模式关闭 · 温度 0')
        result = run_batch_agent(port, base, spec, progress=show_progress,
                                 requested_tonnes=args.quantity, premium_budget_cny=args.premium_budget,
                                 liquidity_budget_cny=args.liquidity_budget, market_risk_inputs=pilot_inputs)
        result['calendar_shift_days'] = CALENDAR_SHIFT.days
    except APIError as error:
        show_progress('LLM 服务', 'STOPPED', f'{type(error).__name__}，请检查服务和网络后重试')
        return 1
    except (OSError, ValueError, TypeError, KeyError, StopIteration, OverflowError) as error:
        print(f'示例未生成，输入或计算异常（{type(error).__name__}：{error}）。')
        return 1

    if pilot_issue is not None:
        result['market_risk_pilot'] = {'status': 'SUSPENDED', 'classification': result['classification'],
                                       'issue': pilot_issue}
        show_progress('价格风险仿真', 'STOPPED', pilot_issue)
    completed = result['status'] == 'EXAMPLE_COMPLETE'
    if completed:
        result['repeatability'] = check_repeatability(runtime, result)
        stable = result['repeatability']
        if stable['status'] == 'DIFFERENT':
            print(f"同输入复跑发现 {len(stable['differences'])} 条产品或定价方案差异，见计算结果。", flush=True)
        elif stable['status'] == 'MATCHED':
            print(f"产品及定价方案与前 {stable['prior_run_count']} 次相同输入的结果一致。", flush=True)
    json_path = output / '计算结果.json'
    contract_path = output / '示例合约.md'
    show_progress('保存仿真结果', 'START')
    try:
        json_text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        markdown = render_example_contract(result) if completed else None
        output.mkdir(parents=True, exist_ok=False)
        json_path.write_text(json_text, encoding='utf-8')
        if markdown is not None:
            contract_path.write_text(markdown, encoding='utf-8')
    except (OSError, ValueError) as error:
        print(f'结果保存未完成（{type(error).__name__}）。')
        return 1
    show_progress('保存仿真结果', 'DONE')
    ask = input if sys.stdin.isatty() and sys.stdout.isatty() else None
    show_batch_result(result, output, ask=ask)
    return 0 if completed else 1


if __name__ == '__main__':
    raise SystemExit(main())
