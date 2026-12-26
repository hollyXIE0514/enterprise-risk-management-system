"""HAA 演示案例与主流程验收。

在临时数据库中加载演示数据，依次验证三类关系，并跑通：
指定/文档复核 → 有效性测试 → 生成凭证 → 复核凭证 → 期末关账 → 集团审计包。

运行：
    python scripts/haa_acceptance.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402

ACTIVE_IDS = ["H-2026-031", "H-2026-018", "H-2026-042", "H-2026-007"]


def check(results: list[dict], name: str, ok: bool, detail: str) -> None:
    results.append({"name": name, "ok": bool(ok), "detail": detail})


def run() -> list[dict]:
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    results: list[dict] = []
    try:
        conn = db.init(path)
        accountant = auth.authenticate(conn, "chenke", "demo1234")
        reviewer = auth.authenticate(conn, "wangmin", "demo1234")
        data = service.bootstrap(conn)
        by_id = {r["id"]: r for r in data["relations"]}
        check(results, "披露模板预置", len(data.get("disclosure") or []) == 9,
              f"{len(data.get('disclosure') or [])} 条披露项目")

        # 案例一：有效关系
        effective = by_id["H-2026-031"]
        check(results, "案例一：有效关系",
              effective["status"] == "active" and effective["valuation"]["reserve"] > 0,
              f"H-2026-031 · {effective['status']} · 抵销 {effective['valuation']['offset']:.2%} · 储备 ¥{effective['valuation']['reserve']:,.0f}")

        # 案例二：需再平衡预警
        warning = by_id["H-2026-007"]
        check(results, "案例二：再平衡预警",
              warning["status"] == "warning" and warning["ratio"] < 0.8,
              f"H-2026-007 · {warning['status']} · 套期比率 {warning['ratio']:.2f} · 抵销 {warning['valuation']['offset']:.2%}")

        # 案例三：已终止关系
        terminated = by_id["H-2025-096"]
        check(results, "案例三：已终止关系",
              terminated["status"] == "terminated" and terminated["valuation"]["reserve"] == 0,
              f"H-2025-096 · {terminated['status']} · 剩余储备 ¥{terminated['valuation']['reserve']:,.0f}")

        # 进入关账前：演示数据仍有待复核项
        before = service.closing_checklist(conn)
        check(results, "关账前检查", before["status"] == "blocked",
              f"状态 {before['status']} · {before['summary']['blocked']} 项阻断")

        # 补齐文档与凭证，跑通主流程
        service.review_document(conn, "H-2026-042", reviewer)
        for rid in ACTIVE_IDS:
            service.generate_entries(conn, rid, accountant)
            service.review_entries(conn, rid, reviewer)
        ready = service.closing_checklist(conn)
        check(results, "主流程：凭证复核后", ready["status"] == "ready",
              f"状态 {ready['status']} · {ready['summary']['passed']}/{ready['summary']['total']} 项通过")

        closed = service.close_period(conn, reviewer)
        check(results, "主流程：期末关账", closed["status"] == "closed",
              f"状态 {closed['status']} · 关账人 {closed.get('closedBy', '')}")

        # 集团审计包
        package = service.audit_package(conn, "group", reviewer)
        check(results, "集团审计包",
              package.get("scope") == "group" and bool(package.get("relations")) and bool(package.get("packageHash")),
              f"{len(package.get('relations', []))} 条关系 · {package.get('period', '')} · hash {str(package.get('packageHash', ''))[:12]}…")
        check(results, "审计链",
              bool(package.get("auditIntegrity", {}).get("ok")),
              f"{package.get('auditIntegrity', {}).get('total', 0)} 条日志通过校验")

        conn.close()
        return results
    finally:
        if os.path.exists(path):
            os.unlink(path)


def main() -> int:
    results = run()
    print("HAA 验收：演示案例 + 主流程")
    print("-" * 72)
    for item in results:
        print(f"{'PASS' if item['ok'] else 'FAIL'}  {item['name']}  {item['detail']}")
    failed = [r for r in results if not r["ok"]]
    print("-" * 72)
    print(f"{len(results) - len(failed)}/{len(results)} 项通过")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
