"""命令行入口：跑单个案例或全部案例。

用法：
    python -m engine.cli cases/case_cf_export.json
    python -m engine.cli --all
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from .models import Case
from .report import build_report, format_report


CASES_DIR = Path(__file__).resolve().parent.parent / "cases"


def load_case(path: Path) -> Case:
    raw = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal, parse_int=Decimal)
    return Case.from_dict(raw)


def run(path: Path) -> int:
    case = load_case(path)
    report = build_report(case.relation, case.valuation)
    print("=" * 78)
    if case.title:
        print(f"案例：{case.title}")
    print(format_report(report))
    return 0 if report["checks"]["balanced"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="套期会计计算内核")
    parser.add_argument("path", nargs="?", help="案例 JSON 路径")
    parser.add_argument("--all", action="store_true", help="运行 cases 目录下全部案例")
    args = parser.parse_args(argv)

    if args.all:
        files = sorted(CASES_DIR.glob("*.json"))
        if not files:
            print(f"未找到案例：{CASES_DIR}")
            return 1
        code = 0
        for file in files:
            code |= run(file)
        return code

    if not args.path:
        parser.print_help()
        return 2

    return run(Path(args.path))


if __name__ == "__main__":
    sys.exit(main())
