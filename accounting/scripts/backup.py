"""数据库备份：SQLite 用 VACUUM INTO，PostgreSQL 用 pg_dump。"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import subprocess
import time
from datetime import datetime
from pathlib import Path


def backup(db_path: str | Path, out_dir: str | Path, keep_days: int = 7) -> Path:
    text = str(db_path)
    if text.startswith("postgresql://") or text.startswith("postgres://"):
        target_dir = Path(out_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"haa-{datetime.now().strftime('%Y%m%d-%H%M%S')}.dump"
        pg_dump = shutil.which("pg_dump")
        if pg_dump is None:
            raise RuntimeError("找不到 pg_dump，请把 PostgreSQL 的 bin 目录加入 PATH")
        subprocess.run([pg_dump, "--dbname", text, "-Fc", "-f", str(target)], check=True)
        if not target.is_file() or target.stat().st_size == 0:
            target.unlink(missing_ok=True)
            raise ValueError("pg_dump 未生成有效备份")
        _cleanup(target_dir, "haa-*.dump", target, keep_days)
        return target

    source = Path(db_path)
    if not source.is_file():
        raise FileNotFoundError(f"数据库不存在：{source}")

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"haa-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"

    conn = sqlite3.connect(source)
    try:
        conn.execute("VACUUM INTO ?", (str(target),))
    finally:
        conn.close()

    check = sqlite3.connect(target)
    try:
        result = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if result != "ok":
        target.unlink(missing_ok=True)
        raise ValueError(f"备份完整性校验失败：{result}")

    _cleanup(target_dir, "haa-*.db", target, keep_days)
    return target


def _cleanup(target_dir: Path, pattern: str, current: Path, keep_days: int) -> None:
    cutoff = time.time() - keep_days * 86400
    for old in target_dir.glob(pattern):
        if old == current:
            continue
        if old.stat().st_mtime < cutoff:
            old.unlink()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="HAA 数据库备份")
    parser.add_argument("--db", default="server/haa.db")
    parser.add_argument("--out", default="backups")
    parser.add_argument("--keep-days", type=int, default=7)
    args = parser.parse_args(argv)

    target = backup(args.db, args.out, args.keep_days)
    print(f"备份完成：{target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
