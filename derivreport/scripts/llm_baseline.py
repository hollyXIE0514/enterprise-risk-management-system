"""捕获 / 比对真实 LLM 回归基线（N2 claims）。

用法：
    # 首次捕获（需要 DEEPSEEK_API_KEY）
    python scripts/llm_baseline.py --update

    # 与基线比对（默认行为；基线存在时）
    python scripts/llm_baseline.py

    # 只跑并打印指标，不写盘
    python scripts/llm_baseline.py --dry-run

产物：
    data/golden/llm_baseline/claims_v1.json   冻结的主张
    data/golden/llm_baseline/meta.json        模型/prompt 版本/包哈希/指标/时间
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"
OUT_DIR = ROOT / "data/golden/llm_baseline"


def _load_state() -> dict:
    from deriv_report.graph.nodes import n0_receive_validate, n1_plan_structure, n2_build_claims

    state: dict = {
        "task_id": "T-LLM-BASELINE",
        "report_type": "HEDGE_STRATEGY_EVAL",
        "input_refs": {
            "case_bundle_path": str(CASE),
            "derivative_bundle_path": str(DERIV),
        },
    }
    for node in (n0_receive_validate, n1_plan_structure, n2_build_claims):
        state.update(node(state) or {})
        if state.get("outcome") not in (None, "SUCCESS"):
            raise SystemExit(f"{node.__name__} 失败：{state.get('outcome')} {state.get('gap_codes')}")
    return state


def _view(state: dict):
    from deriv_report.graph.state import get_view

    return get_view(state)


def main() -> int:
    parser = argparse.ArgumentParser(description="LLM 回归基线")
    parser.add_argument("--update", action="store_true", help="覆盖写入基线")
    parser.add_argument("--dry-run", action="store_true", help="只打印指标")
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    from deriv_report.claims.builder import PROMPT_VERSION
    from deriv_report.config import settings
    from deriv_report.quality.metrics import claim_metrics, compare_metrics, format_report
    from deriv_report.rules.bundle import seal_bundle

    if not settings.DEEPSEEK_API_KEY:
        print("缺少 DEEPSEEK_API_KEY，无法调用真实 LLM（基线捕获需要联网与密钥）")
        return 2

    state = _load_state()
    claims = state.get("claims") or []
    if len(claims) <= 6:
        print(f"只拿到 {len(claims)} 条主张，疑似回退到确定性桩；请检查 LLM 可用性")
        return 3

    view = _view(state)
    metrics = claim_metrics(claims, view)
    gap = state.get("claims_gap") or []
    if gap:
        print(f"⚠ 缺失章节：{gap}（建议重跑 scripts/llm_baseline.py --update）")
    seal = seal_bundle(CASE, DERIV).to_dict()
    meta = {
        "model": settings.DEEPSEEK_MODEL,
        "prompt_version": PROMPT_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "bundles": seal,
        "metrics": metrics,
    }

    print("=== 当前指标 ===")
    print(format_report(metrics))
    if metrics["anchors"]["invalid"]:
        print("锚点异常样例：", metrics["anchors"]["invalid"][:5])

    out_dir: Path = args.out
    claims_path = out_dir / "claims_v1.json"
    meta_path = out_dir / "meta.json"

    if args.dry_run:
        return 0

    if args.update or not claims_path.exists():
        out_dir.mkdir(parents=True, exist_ok=True)
        claims_path.write_text(
            json.dumps(claims, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已写入基线：{claims_path.relative_to(ROOT)}（{len(claims)} 条）")
        return 0

    baseline_claims = json.loads(claims_path.read_text(encoding="utf-8"))
    baseline_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    baseline_metrics = baseline_meta.get("metrics") or claim_metrics(baseline_claims, view)
    problems = compare_metrics(baseline_metrics, metrics)

    print("\n=== 与基线比对 ===")
    if problems:
        for item in problems:
            print("✗", item)
        return 1
    print("✓ 全部指标在容忍度内")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
