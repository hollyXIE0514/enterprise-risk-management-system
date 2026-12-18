"""Explicit live entry point for the synthetic Derivative chain."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.derivative.simulation_llm import OpenAiSimulationPort
from backend.app.derivative.llm_config import load_llm_config
from backend.app.derivative.simulation_runner import run_simulation
from backend.app.derivative.simulation_output import build_test_output
from backend.app.derivative.simulation_console import TerminalProgress


SAFE_STAGE_FAILURES = (
    'collar_quote_source_or_permission_invalid',
    'assumption validation failed after one revision',
    'candidate proposal failed after one revision',
    'ASSUMPTIONS response failed validation after bounded revision',
    'CANDIDATES response failed validation after bounded revision',
    'SELECTION response failed validation after bounded revision',
)


def safe_failure_reason(error: ValueError) -> str:
    message = str(error)
    return message if message in SAFE_STAGE_FAILURES else type(error).__name__


def prepare_console_encoding(stream) -> None:
    if hasattr(stream, 'reconfigure') and hasattr(stream, 'isatty') and not stream.isatty():
        stream.reconfigure(encoding='utf-8')


def execute_simulation(port, fixture, output, console: TerminalProgress) -> int:
    record = run_simulation(port, fixture, progress=console.update)
    result = build_test_output(record)
    console.update('OUTPUT', 'START')
    try:
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    except OSError:
        console.stop('output_write_failed')
        return 1
    console.update('OUTPUT', 'DONE')
    console.finish(result, str(output))
    return 0 if result['status'] == 'TEST_COMPLETE' else 1


def main() -> int:
    prepare_console_encoding(sys.stdout)
    parser = argparse.ArgumentParser(description='运行一次合成数据的 Derivative 模型仿真')
    parser.add_argument('--output', required=True, help='项目目录内尚不存在的 JSON 结果路径')
    args = parser.parse_args()
    console = TerminalProgress(sys.stdout)
    console.begin()
    console.update('CONFIG', 'START')
    try:
        config = load_llm_config(ROOT)
    except ValueError:
        console.stop('config_missing')
        return 2
    console.update('CONFIG', 'DONE')
    output = Path(args.output).resolve()
    if not output.is_relative_to(ROOT) or output.exists() or not output.parent.is_dir():
        console.update('OUTPUT', 'STOPPED', '请使用项目内尚不存在的 JSON 文件路径')
        return 2
    from openai import OpenAI
    fixture = json.loads((ROOT / '仿真数据' / '单企业业务基线.json').read_text(encoding='utf-8'))
    fixture['simulation_option_quotes'] = json.loads((ROOT / '仿真数据' / '共享补充数据' / '美式期货看涨测试报价_v1.json').read_text(encoding='utf-8'))
    fixture['simulation_collar_quotes'] = json.loads((ROOT / '仿真数据' / '共享补充数据' / '场外领口测试报价_v1.json').read_text(encoding='utf-8'))
    client_options = {'api_key': config.api_key}
    if config.base_url:
        client_options['base_url'] = config.base_url
    port = OpenAiSimulationPort(OpenAI(**client_options), config.model)
    try:
        return execute_simulation(port, fixture, output, console)
    except ValueError as error:
        console.stop(safe_failure_reason(error))
        return 1
    except (KeyError, TypeError) as error:
        console.stop(type(error).__name__)
        return 1
    except Exception:
        console.stop('provider_request_failed')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
