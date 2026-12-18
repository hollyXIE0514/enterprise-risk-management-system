"""PowerShell entry point for the isolated Derivative simulation."""

import argparse
from datetime import datetime
from pathlib import Path
import subprocess
import sys
from uuid import uuid4


ROOT = Path(__file__).resolve().parent


def _new_run_id() -> str:
    return f"{datetime.now():%Y%m%d_%H%M%S_%f}_{uuid4().hex[:8]}"


def run_menu(*, ask=input, say=print, launch=subprocess.run, root=ROOT,
             run_id=_new_run_id, details=None) -> int:
    """Choose a data source and hand the confirmed simulation to its CLI."""
    while True:
        say("\nDerivative 运行入口")
        say("1. RiskCase 行情混合仿真（v2.3）")
        say("2. 真实数据（尚未接通）")
        say("0. 退出")
        try:
            choice = ask("请选择 0、1 或 2：").strip()
        except (EOFError, KeyboardInterrupt):
            say("\n已退出。")
            return 0

        if choice == "0":
            say("已退出。")
            return 0
        if choice == "2":
            say("真实数据尚未接通；请选择仿真数据或退出。")
            continue
        if choice != "1":
            say("请输入 0、1 或 2。")
            continue

        root = Path(root).resolve()
        output_dir = root / "仿真数据"
        if not output_dir.is_dir():
            say("本轮未完成：找不到仿真数据目录。")
            return 1
        output = root / "runtime" / f"RiskCase混合仿真_{run_id()}"
        options = ("--details", details) if details else ()
        command = [sys.executable, "-B", str(output_dir / "run_multibatch_example.py"),
                   "--output-dir", str(output), "--riskcase", *options]
        if output.exists():
            say("本轮未完成：结果路径已存在，未覆盖。")
            return 1

        try:
            completed = launch(command, cwd=root, check=False)
        except (OSError, KeyboardInterrupt) as exc:
            say(f"本轮未完成：无法启动或运行中断（{type(exc).__name__}）。")
            return 1
        if completed.returncode != 0:
            say("本轮未完成，请查看上方停估或错误原因。")
        return completed.returncode


def main() -> int:
    if not sys.stdin.isatty():
        sys.stdin.reconfigure(encoding='utf-8')
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    parser = argparse.ArgumentParser(description='Derivative 交互入口')
    parser.add_argument('--details', choices=('input', 'output', 'all'), help='打印仿真输入或输出明细')
    return run_menu(details=parser.parse_args().details)


if __name__ == "__main__":
    raise SystemExit(main())
