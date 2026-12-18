"""导出审核反馈评测集（v8-F）。

用法：
    python scripts/build_eval_set.py            # 写 data/golden/feedback_eval.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from deriv_report.store.feedback import list_feedback
from deriv_report.store.mongo import get_db


def main() -> int:
    parser = argparse.ArgumentParser(description="导出反馈评测集")
    parser.add_argument("--out", type=Path, default=ROOT / "data/golden/feedback_eval.json")
    args = parser.parse_args()

    db = get_db()
    rows = list_feedback(limit=5000)
    entries: list[dict] = []
    for row in rows:
        task = db["dr_tasks"].find_one(
            {"task_id": row["task_id"]}, {"claims": 1, "_id": 0}
        ) or {}
        claims = task.get("claims") or []
        targets = set(row.get("targets") or [])
        claim_ids = set(row.get("claim_ids") or [])
        selected = [
            {"claim_id": c.get("claim_id"), "section_id": c.get("section_id"), "claim_text": c.get("claim_text")}
            for c in claims
            if (c.get("claim_id") in claim_ids) or (not claim_ids and c.get("section_id") in targets)
        ]
        entries.append(
            {
                "task_id": row["task_id"],
                "version": row.get("version"),
                "decision": row.get("decision"),
                "reviewer": row.get("reviewer"),
                "feedback": row.get("feedback"),
                "targets": list(targets),
                "claims": selected,
                "at": row.get("at"),
            }
        )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(entries),
        "entries": entries,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"导出 {len(entries)} 条反馈 → {args.out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
