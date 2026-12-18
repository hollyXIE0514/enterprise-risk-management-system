"""辩论裁决离线评估：对照人工标注算 precision / recall（v8-F）。

用法：
    # 先准备标注文件（claim_id → SUPPORT / CHALLENGE / FAIL）
    python scripts/eval_debate.py --labels data/golden/debate_labels.json
    python scripts/eval_debate.py --engine llm      # 用真实 LLM 重跑辩论
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"
BASE = ROOT / "data/golden/llm_baseline/claims_v1.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="辩论裁决评估")
    parser.add_argument("--labels", type=Path, default=ROOT / "data/golden/debate_labels.json")
    parser.add_argument("--engine", choices=["fallback", "llm"], default="fallback")
    args = parser.parse_args()

    if not args.labels.exists():
        print(f"缺少标注文件：{args.labels}（格式见 debate_labels.example.json）")
        return 2
    if args.engine == "fallback":
        os.environ["DEEPSEEK_API_KEY"] = ""  # 强制走确定性兜底

    from deriv_report.adapters.upstream_v3 import build_logical_view
    from deriv_report.graph.nodes.n3_debate import n3_debate
    from deriv_report.quality.debate_eval import evaluate

    labels = {
        k: v for k, v in json.loads(args.labels.read_text(encoding="utf-8")).items() if not k.startswith("_")
    }
    claims = json.loads(BASE.read_text(encoding="utf-8"))
    view = build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )
    state = {
        "task_id": "T-EVAL-DEBATE",
        "report_type": "HEDGE_STRATEGY_EVAL",
        "logical_view": view.model_dump_json(),
        "claims": claims,
    }
    patch = n3_debate(state)
    result = evaluate(labels, patch.get("debate_records") or [])

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
