"""P1 验证脚本：跳过 LangGraph，直跑 N0→N6，再用 Typst 出 PDF。

节点保持纯函数，因此可以像链路一样顺序调用（符合"节点可独立 CLI 运行"的纪律）。

用法：
    .venv/Scripts/python scripts/render_typst.py
    .venv/Scripts/python scripts/render_typst.py --package assumption
    .venv/Scripts/python scripts/render_typst.py --case <a.json> --deriv <b.json> --task-id T-XXX
    .venv/Scripts/python scripts/render_typst.py --a2b --repro --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from deriv_report.datasets import case_bundle_path, derivative_bundle_path, latest_dataset

_LATEST = latest_dataset(ROOT / "data" / "bundles" / "inbox")
if _LATEST is None:
    raise SystemExit("data/bundles/inbox 下没有合法数据集（需含 case_bundle.json / derivative_bundle.json）")

PACKAGES = {
    "real": (
        case_bundle_path(_LATEST),
        derivative_bundle_path(_LATEST),
    ),
    "assumption": (
        ROOT / "tests/fixtures/assumption_based/case_bundle_v3.0.json",
        ROOT / "tests/fixtures/assumption_based/derivative_bundle_v3.0.json",
    ),
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_state(case_path: Path, deriv_path: Path, task_id: str, report_type: str) -> dict:
    """顺序执行 N0→N6（N6 不含审核 interrupt）。"""
    from deriv_report.graph.nodes import (
        n0_receive_validate,
        n1_plan_structure,
        n2_build_claims,
        n4_render,
        n5_verify,
        n6_finalize,
    )

    state: dict = {
        "task_id": task_id,
        "report_type": report_type,
        "input_refs": {
            "case_bundle_path": str(case_path),
            "derivative_bundle_path": str(deriv_path),
        },
    }
    for node in (n0_receive_validate, n1_plan_structure, n2_build_claims, n4_render, n5_verify, n6_finalize):
        patch = node(state) or {}
        state.update(patch)
        if state.get("outcome") not in (None, "SUCCESS"):
            raise SystemExit(f"链路在 {node.__name__} 提前退出：outcome={state.get('outcome')} gap={state.get('gap_codes')}")
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description="用 Typst 渲染 DerivReport 报告（P1）")
    parser.add_argument("--package", choices=sorted(PACKAGES), default="real", help="golden 包（默认 real）")
    parser.add_argument("--case", type=Path, help="自定义 case bundle")
    parser.add_argument("--deriv", type=Path, help="自定义 derivative bundle")
    parser.add_argument("--task-id", default="T-TYPST-P1", help="任务 ID（决定输出目录）")
    parser.add_argument("--report-type", default="HEDGE_STRATEGY_EVAL")
    parser.add_argument("--out", type=Path, help="输出目录（默认 data/reports/<task-id>/draft）")
    parser.add_argument("--a2b", action="store_true", help="额外产出 PDF/A-2b 正式件")
    parser.add_argument("--repro", action="store_true", help="关闭缓存再编译一次，比对字节一致性")
    parser.add_argument("--llm", action="store_true", help="允许调用真实 LLM（默认离线走确定性桩）")
    parser.add_argument("--json", action="store_true", help="以 JSON 打印结果")
    args = parser.parse_args()

    if not args.llm:
        os.environ["DEEPSEEK_API_KEY"] = ""

    case_path, deriv_path = PACKAGES[args.package]
    if args.case:
        case_path = args.case
    if args.deriv:
        deriv_path = args.deriv
    for path in (case_path, deriv_path):
        if not path.exists():
            raise SystemExit(f"bundle 不存在: {path}")

    from deriv_report.graph.state import get_view
    from deriv_report.render.edit_view import write_edit_view
    from deriv_report.render.page_map import build_page_map
    from deriv_report.render.typst import compile_typst, render_report

    t0 = time.perf_counter()
    state = build_state(case_path, deriv_path, args.task_id, args.report_type)
    chain_ms = int((time.perf_counter() - t0) * 1000)

    out_dir = args.out or (ROOT / "data/reports" / args.task_id / "draft")
    result = render_report(
        get_view(state),
        state["claims"],
        task_id=args.task_id,
        out_dir=out_dir,
        draft=True,
    )

    # 编辑视图 + 块→页码映射（与 N7a 一致）
    mapped = build_page_map(result.workdir) if result.ok else None
    pages = mapped.pages if (mapped and mapped.ok) else {}
    edit_path = write_edit_view(
        result.doc, result.data, Path(out_dir) / "edit_view.html", draft=True, pages=pages
    )

    payload = {
        "ok": result.ok,
        "task_id": args.task_id,
        "package": args.package,
        "case_sha256": sha256(case_path),
        "deriv_sha256": sha256(deriv_path),
        "claims": len(state["claims"]),
        "chapters": 13,
        "chain_ms": chain_ms,
        "render_ms": result.elapsed_ms,
        "cached": result.cached,
        "pdf": str(result.pdf) if result.pdf else None,
        "pdf_bytes": Path(result.pdf).stat().st_size if result.pdf else None,
        "workdir": str(result.workdir),
        "edit_view": str(edit_path),
        "page_map_blocks": len(pages),
        "page_map_ms": mapped.elapsed_ms if mapped else None,
        "log": result.log[-10:],
    }

    if args.a2b and result.pdf:
        a2b = compile_typst(
            result.workdir,
            result.workdir / "report_a2b.pdf",
            report_date=result.data["meta"]["report_date"],
            pdf_standard="a-2b",
            use_cache=False,
        )
        payload["a2b"] = {
            "ok": a2b.ok,
            "pdf": str(a2b.pdf) if a2b.pdf else None,
            "elapsed_ms": a2b.elapsed_ms,
        }

    if args.repro and result.pdf:
        again = compile_typst(
            result.workdir,
            result.workdir / "report_repro.pdf",
            report_date=result.data["meta"]["report_date"],
            use_cache=False,
        )
        h1 = sha256(Path(result.pdf))
        h2 = sha256(again.pdf) if again.pdf else ""
        payload["repro"] = {"hash1": h1, "hash2": h2, "identical": h1 == h2}

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[{payload['package']}] task={payload['task_id']}")
        print(f"  链路 N0→N6 : {chain_ms} ms, claims={payload['claims']}")
        print(f"  Typst 排版 : {payload['render_ms']} ms, cached={payload['cached']}")
        print(f"  PDF        : {payload['pdf']} ({payload['pdf_bytes']} bytes)")
        print(f"  编辑视图   : {payload['edit_view']}")
        print(f"  页码映射   : {payload['page_map_blocks']} blocks / {payload['page_map_ms']} ms")
        if "a2b" in payload:
            print(f"  PDF/A-2b   : {payload['a2b']['pdf']} ok={payload['a2b']['ok']}")
        if "repro" in payload:
            print(f"  可复现     : {payload['repro']['identical']} ({payload['repro']['hash1'][:16]}…)")
        if payload["log"]:
            print("  log:")
            for line in payload["log"]:
                print("    " + line)

    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
