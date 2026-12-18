"""告警检查（v8-G）：积压、租约冲突、卡住的任务。

用法：
    python scripts/check_alerts.py           # 有告警时退出码 1
    python scripts/check_alerts.py --json    # 机器可读输出

建议 cron 每分钟执行一次，非零退出码交给告警系统。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from deriv_report.ops.alerts import collect_alerts


def main() -> int:
    parser = argparse.ArgumentParser(description="DerivReport 告警检查")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    alerts = collect_alerts()
    if args.json:
        print(json.dumps({"alerts": alerts}, ensure_ascii=False, indent=2))
    else:
        if not alerts:
            print("OK：无告警")
        for item in alerts:
            print("ALERT:", item)
    return 1 if alerts else 0


if __name__ == "__main__":
    raise SystemExit(main())
