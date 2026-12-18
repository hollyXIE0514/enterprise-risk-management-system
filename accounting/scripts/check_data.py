"""导入前预检：只解析和校验，不写库。

用法：
    python3 scripts/check_data.py --db server/haa.db \
        --exposures exposures.csv --instruments instruments.csv \
        --valuations valuations.csv --gl gl.csv
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402


def check_exposures(conn: sqlite3.Connection | None, text: str) -> str:
    rows = service.parse_exposure_csv(text)
    if conn is not None:
        known = {r["name"] for r in conn.execute("SELECT name FROM entity").fetchall()}
        missing = {r["entity"] for r in rows} - known
        if missing:
            raise ValueError("主体不存在：" + "、".join(sorted(missing)))
    return f"{len(rows)} 行"


def check_instruments(conn: sqlite3.Connection | None, text: str) -> str:
    rows = service.parse_instrument_csv(text)
    if conn is not None:
        existing = {r["id"] for r in conn.execute("SELECT id FROM instrument").fetchall()}
        conflicts = {r["ref"] for r in rows} & existing
        if conflicts:
            raise ValueError("合约号已存在，导入会覆盖：" + "、".join(sorted(conflicts)))
    return f"{len(rows)} 行"


def check_valuations(conn: sqlite3.Connection | None, text: str) -> str:
    rows = service.parse_valuation_csv(text)
    if conn is not None:
        known = {r["id"] for r in conn.execute("SELECT id FROM hedge_relation").fetchall()}
        missing = {r["relation_id"] for r in rows} - known
        if missing:
            raise ValueError("关系不存在：" + "、".join(sorted(missing)))
    return f"{len(rows)} 行"


def check_gl(conn: sqlite3.Connection | None, text: str) -> str:
    rows = service.parse_gl_csv(text)
    return f"{len(rows)} 行"


CHECKS = {
    "exposures": ("敞口", check_exposures),
    "instruments": ("合约", check_instruments),
    "valuations": ("估值", check_valuations),
    "gl": ("总账", check_gl),
}


def run(files: dict[str, str | None], db_path: str | None = None) -> dict:
    conn = None
    if db_path and Path(db_path).is_file():
        conn = db.connect(db_path)

    results = []
    try:
        for kind, label_and_check in CHECKS.items():
            label, check = label_and_check
            path = files.get(kind)
            if not path:
                continue
            try:
                text = Path(path).read_text(encoding="utf-8-sig")
                detail = check(conn, text)
                results.append({"kind": kind, "label": label, "path": path, "ok": True, "detail": detail})
            except Exception as exc:  # 预检要收集所有错误，不中断
                results.append({"kind": kind, "label": label, "path": path, "ok": False, "error": str(exc)})
    finally:
        if conn is not None:
            conn.close()

    if not results:
        raise ValueError("没有指定要检查的文件")
    return {"ok": all(r["ok"] for r in results), "results": results}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="导入前数据预检")
    parser.add_argument("--db", default=None)
    parser.add_argument("--exposures")
    parser.add_argument("--instruments")
    parser.add_argument("--valuations")
    parser.add_argument("--gl")
    args = parser.parse_args(argv)

    report = run({
        "exposures": args.exposures,
        "instruments": args.instruments,
        "valuations": args.valuations,
        "gl": args.gl,
    }, args.db)

    for item in report["results"]:
        mark = "通过" if item["ok"] else "失败"
        detail = item["detail"] if item["ok"] else item["error"]
        print(f"[{mark}] {item['label']}：{detail}")
    print("预检" + ("通过" if report["ok"] else "未通过"))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
