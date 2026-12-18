"""Prompt 迭代评测：生成一次 → 记录指标 → 与上一次对比（v8-F）。

用法：
    python scripts/eval_prompts.py --tag v6-tighten          # 真实生成（有 key）
    python scripts/eval_prompts.py --tag replay --replay     # 只读缓存（不花钱）
    python scripts/eval_prompts.py --tag v6-tighten --semantic  # 附带引用语义核验

产物：`data/eval/prompt_eval.jsonl`（每次一行，追加）
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"
OUT = ROOT / "data/eval/prompt_eval.jsonl"


def main() -> int:
    parser = argparse.ArgumentParser(description="prompt 迭代评测")
    parser.add_argument("--tag", default="default")
    parser.add_argument("--replay", action="store_true", help="只读缓存，不调用 LLM")
    parser.add_argument("--semantic", action="store_true", help="附带引用语义核验（会产生调用）")
    args = parser.parse_args()

    if args.replay:
        os.environ["REPLAY_MODE"] = "true"

    from deriv_report.claims.builder import PROMPT_VERSION
    from deriv_report.graph.nodes import n0_receive_validate, n1_plan_structure, n2_build_claims
    from deriv_report.quality.metrics import claim_metrics
    from deriv_report.quality.prompt_eval import diff_runs, format_diff, summarize_run
    from deriv_report.quality.prose import score_claim
    from deriv_report.store.llm_calls import summarize

    task_id = f"EVAL-{args.tag}-{datetime.now().strftime('%H%M%S')}"
    state = {
        "task_id": task_id,
        "report_type": "HEDGE_STRATEGY_EVAL",
        "input_refs": {"case_bundle_path": str(CASE), "derivative_bundle_path": str(DERIV)},
    }
    for node in (n0_receive_validate, n1_plan_structure, n2_build_claims):
        state.update(node(state) or {})

    claims = state.get("claims") or []
    from deriv_report.adapters.upstream_v3 import build_logical_view

    view = build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )

    metrics = claim_metrics(claims, view)
    prose_avg = round(sum(score_claim(c.get("claim_text", ""))["score"] for c in claims) / max(len(claims), 1), 1)
    semantic = None
    if args.semantic:
        from deriv_report.verify.semantic import verify_claims

        semantic = verify_claims(claims, view, task_id=task_id)
    cost = summarize(task_id)

    run = summarize_run(
        metrics,
        prose_avg=prose_avg,
        semantic=semantic,
        cost=cost,
        prompt_version=PROMPT_VERSION,
    )
    run["tag"] = args.tag
    run["at"] = datetime.now().isoformat(timespec="seconds")
    run["claims_gap"] = state.get("claims_gap") or []

    OUT.parent.mkdir(parents=True, exist_ok=True)
    previous = None
    if OUT.exists():
        lines = [json.loads(line) for line in OUT.read_text(encoding="utf-8").splitlines() if line.strip()]
        same_tag = [line for line in lines if line.get("tag") == args.tag]
        previous = same_tag[-1] if same_tag else (lines[-1] if lines else None)
    with OUT.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(run, ensure_ascii=False) + "\n")

    print(json.dumps({k: run[k] for k in ("claims", "sections", "anchor_rate", "literal_numbers", "prose_avg", "unsupported_ratio", "total_tokens", "cost_yuan")}, ensure_ascii=False, indent=2))
    if previous:
        print("\n=== 与上一次对比（", previous.get("tag"), ") ===")
        print(format_diff(diff_runs(previous, run)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
