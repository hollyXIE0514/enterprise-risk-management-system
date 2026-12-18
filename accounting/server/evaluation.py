"""工具层评测集：30 道基准题，逐题在独立临时库上执行并精确比对关键字段。"""

from __future__ import annotations

import json
import os
import sys
import tempfile

from . import auth, db, tools

CASES = [
    {"id": "E01", "tool": "get_relation", "args": {"id": "H-2026-031"}, "expect": {"status": "active"}},
    {"id": "E02", "tool": "get_relation", "args": {"id": "H-2026-007"}, "expect": {"status": "warning"}},
    {"id": "E03", "tool": "get_relation", "args": {"id": "H-2025-096"}, "expect": {"status": "terminated"}},
    {"id": "E04", "tool": "get_relation", "args": {"id": "H-2026-018"}, "expect": {"ratio": 1.0}},
    {"id": "E05", "tool": "get_relation", "args": {"id": "H-2026-042"}, "expect": {"valuation.reserve": 0.0}},
    {"id": "E06", "tool": "get_relation", "args": {"id": "H-2026-031"}, "expect": {"valuation.instrumentFV": 31000.0}},
    {"id": "E07", "tool": "get_relation", "args": {"id": "H-2026-007"}, "expect": {"valuation.reserve": 158000.0}},
    {"id": "E08", "tool": "get_report", "args": {"id": "H-2026-031"}, "expect": {"measurement.ineffective_pnl": "1000.00"}},
    {"id": "E09", "tool": "get_report", "args": {"id": "H-2026-042"}, "expect": {"measurement.ineffective_pnl": "-70000.00"}},
    {"id": "E10", "tool": "get_report", "args": {"id": "H-2026-018"}, "expect": {"effectiveness.offset": "0.9524"}},
    {"id": "E11", "tool": "get_report", "args": {"id": "H-2026-031"}, "expect": {"eligible": True}},
    {"id": "E12", "tool": "get_report", "args": {"id": "H-2026-042"}, "expect": {"checks.balanced": True}},
    {"id": "E13", "tool": "list_alerts", "args": {}, "expect": {"0.relationId": "H-2026-007"}},
    {"id": "E14", "tool": "list_alerts", "args": {}, "expect": {"2.title": "指定备忘录待复核"}},
    {"id": "E15", "tool": "get_data_quality", "args": {}, "expect": {"summary.relations": 4}},
    {"id": "E16", "tool": "get_data_quality", "args": {}, "expect": {"summary.issues": 4}},
    {"id": "E17", "tool": "get_data_quality", "args": {}, "expect": {"market.ok": True}},
    {"id": "E18", "tool": "export_audit_package", "args": {}, "expect": {"relations.0.id": "H-2026-031"}},
    {"id": "E19", "tool": "export_audit_package", "args": {}, "expect": {"logs.0.action": "生成分录"}},
    {"id": "E20", "tool": "run_effectiveness_test", "args": {"id": "H-2026-031"}, "expect": {"tests.0.conclusion": "有效"}},
    {"id": "E21", "tool": "run_effectiveness_test", "args": {"id": "H-2026-007"}, "expect": {"tests.0.conclusion": "需再平衡"}},
    {"id": "E22", "tool": "generate_entries", "args": {"id": "H-2026-031"}, "expect": {"entriesMeta.status": "draft"}},
    {"id": "E23", "tool": "generate_entries", "args": {"id": "H-2026-031"}, "expect": {"entriesMeta.version": 1}},
    {"id": "E24", "tool": "generate_entries", "args": {"id": "H-2026-042"}, "expect": {"entries.1.summary": "套期工具公允价值变动"}},
    {"id": "E25", "tool": "revalue", "args": {"id": "H-2026-031"}, "expect": {"valuation.instrumentFV": 31000.0}},
    {"id": "E26", "tool": "revalue", "args": {"id": "H-2026-007"}, "expect": {"valuation.instrumentFV": 158000.0}},
    {"id": "E27", "tool": "diagnose_relation", "args": {"id": "H-2026-007"}, "expect": {"summary.high": 2}},
    {"id": "E28", "tool": "diagnose_relation", "args": {"id": "H-2026-031"}, "expect": {"summary.total": 0}},
    {"id": "E29", "tool": "generate_memo", "args": {"id": "H-2026-031"}, "expect": {"validation.passed": True}},
    {"id": "E30", "tool": "generate_memo", "args": {"id": "H-2026-042"}, "expect": {"validation.checked": 7}},
]


def _pick(data, path: str):
    current = data
    for part in path.split("."):
        if isinstance(current, list):
            current = current[int(part)]
        else:
            current = current[part]
    return current


def run_case(conn, case: dict, user: dict) -> dict:
    try:
        result = tools.execute(conn, case["tool"], case["args"], user)["result"]
    except Exception as exc:
        return {"id": case["id"], "tool": case["tool"], "passed": False,
                "mismatches": [], "error": str(exc)}

    mismatches = []
    for path, expected in case["expect"].items():
        try:
            actual = _pick(result, path)
        except Exception:
            actual = "<missing>"
        if actual != expected:
            mismatches.append({"path": path, "expected": expected, "actual": actual})

    return {
        "id": case["id"],
        "tool": case["tool"],
        "passed": not mismatches,
        "mismatches": mismatches,
    }


def run_suite(cases: list[dict] | None = None) -> dict:
    cases = cases or CASES
    results = []
    for case in cases:
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        conn = None
        try:
            conn = db.init(path)
            user = auth.authenticate(conn, "chenke", "demo1234")
            results.append(run_case(conn, case, user))
        finally:
            if conn is not None:
                conn.close()
            os.unlink(path)

    passed = sum(1 for r in results if r["passed"])
    return {
        "total": len(results),
        "passed": passed,
        "rate": round(passed / len(results), 4) if results else 0,
        "results": results,
    }


def main() -> int:
    report = run_suite()
    print(f"评测完成：{report['passed']}/{report['total']} 通过，通过率 {report['rate']:.2%}")
    for item in report["results"]:
        if not item["passed"]:
            print(f"  {item['id']} {item['tool']} 失败：{item.get('error') or item['mismatches']}")
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
