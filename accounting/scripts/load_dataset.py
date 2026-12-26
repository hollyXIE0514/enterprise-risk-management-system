"""把可替换数据集（manifest + case/derivatives/report）导入数据库。

演示：python3 scripts/load_dataset.py --complete
生产替换：同一命令，换 manifest 和 HAA_DATABASE_URL，不加 --complete。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, bundles, db, mode, service, upstream_store  # noqa: E402

DEFAULT_MANIFEST = ROOT / "examples" / "demo-dataset" / "manifest.json"


def load_payload(case_dir: Path) -> dict:
    return {
        "case": json.loads((case_dir / "case.json").read_text(encoding="utf-8")),
        "derivatives": json.loads((case_dir / "derivatives.json").read_text(encoding="utf-8")),
        "report": json.loads((case_dir / "report.json").read_text(encoding="utf-8")),
    }


def validate_payload(payload: dict) -> None:
    bundles.validate_case(payload["case"])
    bundles.validate_derivatives(payload["derivatives"], payload["case"])
    report = payload.get("report")
    if report is not None:
        if report.get("case_bundle_id") != payload["case"].get("bundle_id"):
            raise bundles.BundleError("报告包 case_bundle_id 不一致")
        if report.get("derivatives_bundle_id") != payload["derivatives"].get("bundle_id"):
            raise bundles.BundleError("报告包 derivatives_bundle_id 不一致")


def complete_relation(conn, relation_id: str, user: dict, errors: list[str],
                      approver: dict | None = None) -> None:
    approver = approver or user
    try:
        service.approve(conn, relation_id, approver, "approved", "演示数据集自动完成")
        service.run_test(conn, relation_id, actor=user["name"])
        service.generate_entries(conn, relation_id, user)
        service.review_entries(conn, relation_id, approver)
    except Exception as exc:
        errors.append(f"{relation_id}：{exc}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="导入可替换数据集")
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--db", default=None, help="SQLite 路径或 PostgreSQL DSN；默认读 HAA_DATABASE_URL/HAA_DB")
    parser.add_argument("--dry-run", action="store_true", help="只校验，不写库")
    parser.add_argument("--complete", action="store_true", help="演示模式：自动审批、测试、生成并复核凭证")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="demo1234")
    args = parser.parse_args(argv)

    manifest_path = Path(args.manifest)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    base = manifest_path.parent
    loaded = []
    for item in manifest.get("cases", []):
        payload = load_payload(base / item["dir"])
        try:
            validate_payload(payload)
        except Exception as exc:
            loaded.append({"taskId": item.get("taskId"), "ok": False, "error": str(exc)})
            continue
        loaded.append({"taskId": item.get("taskId"), "ok": True, "payload": payload})

    bad = [x for x in loaded if not x["ok"]]
    if args.dry_run:
        print(json.dumps({"dataset": manifest.get("dataset_id"), "validated": len(loaded) - len(bad),
                          "errors": bad}, ensure_ascii=False, indent=2))
        return 1 if bad else 0
    if bad:
        print(json.dumps({"errors": bad}, ensure_ascii=False, indent=2))
        return 1

    target = args.db or os.environ.get("HAA_DATABASE_URL") or os.environ.get("HAA_DB") or str(ROOT / "server" / "haa.db")
    conn = db.init(target, demo=False, admin_password=args.password)
    mode.set_override("connected")
    user = auth.authenticate(conn, args.username, args.password)
    if user is None:
        print(f"找不到账号 {args.username}，请用 --username/--password 指定管理员", file=sys.stderr)
        mode.clear_override()
        conn.close()
        return 1

    # 四眼原则：数据集自动审批使用第二个账号，不能由导入人自己审批。
    approver = auth.authenticate(conn, "dataset-reviewer", args.password)
    if approver is None:
        auth.create_user(conn, "U-DATASET-REVIEW", "dataset-reviewer", "数据集复核人", "reviewer", args.password)
        conn.commit()
        approver = auth.authenticate(conn, "dataset-reviewer", args.password)

    conn.execute(
        "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('dataset', ?)",
        (json.dumps({"dataset_id": manifest.get("dataset_id"), "version": manifest.get("version"),
                     "source": manifest.get("source"), "as_of": manifest.get("as_of"),
                     "loaded_at": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False),),
    )
    conn.commit()

    results = []
    for item in loaded:
        payload = item["payload"]
        for key, bundle_type in (("case", "case"), ("derivatives", "derivatives"), ("report", "report")):
            upstream_store.record(conn, bundle_type, payload[key], status="imported")
        conn.commit()
        try:
            result = bundles.import_package(conn, payload, user)
            rel_ids = [r["relationId"] for r in result.get("relations", [])]
            errors = []
            if args.complete:
                for rid in rel_ids:
                    complete_relation(conn, rid, user, errors, approver)
            results.append({"taskId": item["taskId"], "ok": True, "batchId": result.get("batchId"),
                            "relations": rel_ids, "gaps": result.get("gaps", []), "errors": errors})
        except Exception as exc:
            for key in ("case", "derivatives", "report"):
                upstream_store.set_status(conn, payload[key].get("bundle_id", ""), "rejected", str(exc))
            conn.commit()
            results.append({"taskId": item["taskId"], "ok": False, "error": str(exc)})

    summary = {"dataset": manifest.get("dataset_id"), "target": target,
               "cases": len(results), "ok": sum(1 for r in results if r["ok"]),
               "results": results}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    mode.clear_override()
    conn.close()
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
