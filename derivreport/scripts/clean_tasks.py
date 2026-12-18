"""清理测试任务（v8 之后测试已隔离到 derivreport_test，此脚本用于清理历史污染）。

用法：
    python scripts/clean_tasks.py --dry-run          # 只看会删哪些
    python scripts/clean_tasks.py --yes              # 真删（默认前缀 TASK- / T- / EVAL-）
    python scripts/clean_tasks.py --yes --keep DEMO-11291741
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deriv_report.store.mongo import get_db

DEFAULT_PREFIXES = ("TASK-", "T-", "EVAL-")
COLLECTIONS = (
    "dr_tasks",
    "dr_reports",
    "dr_verifications",
    "dr_audit_packages",
    "dr_reviews",
    "dr_feedback",
    "dr_edit_history",
    "dr_edit_drafts",
    "dr_audit_log",
    "dr_llm_calls",
    "dr_report_versions",
)


def main() -> int:
    parser = argparse.ArgumentParser(description="清理测试任务")
    parser.add_argument("--prefix", action="append", default=None, help="任务 id 前缀，可多次指定")
    parser.add_argument("--keep", action="append", default=[], help="保留的 task_id，可多次指定")
    parser.add_argument("--dry-run", action="store_true", default=False)
    parser.add_argument("--yes", action="store_true", help="确认执行删除")
    args = parser.parse_args()

    prefixes = tuple(args.prefix or DEFAULT_PREFIXES)
    db = get_db()
    ids = [
        doc["task_id"]
        for doc in db["dr_tasks"].find({"task_id": {"$not": {"$in": args.keep}}}, {"task_id": 1, "_id": 0})
        if any(str(doc["task_id"]).startswith(p) for p in prefixes)
    ]

    print(f"库：{db.name}")
    print(f"前缀：{prefixes}  命中：{len(ids)} 个任务")
    for task_id in ids[:10]:
        print("  -", task_id)
    if len(ids) > 10:
        print(f"  … 其余 {len(ids) - 10} 个")

    if args.dry_run or not args.yes:
        print("（未删除；加 --yes 执行）")
        return 0

    total = 0
    for name in COLLECTIONS:
        result = db[name].delete_many({"task_id": {"$in": ids}})
        total += result.deleted_count
    print(f"已删除 {len(ids)} 个任务、{total} 条关联记录")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
