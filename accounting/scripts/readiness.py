"""技术验收证据采集：测试、评测、审计链、备份、数据质量。"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import backup  # noqa: E402
from server import audit, db, evaluation, service, mode  # noqa: E402


def run_tests() -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=300,
    )
    output = proc.stdout + proc.stderr
    match = re.search(r"Ran (\d+) tests", output)
    count = int(match.group(1)) if match else 0
    return {"passed": proc.returncode == 0, "count": count,
            "tail": output.strip().splitlines()[-3:] if output.strip() else []}


def counts(conn) -> dict:
    def one(sql):
        return conn.execute(sql).fetchone()[0]

    return {
        "relations": one("SELECT COUNT(*) FROM hedge_relation"),
        "exposures": one("SELECT COUNT(*) FROM exposure"),
        "attachments": one("SELECT COUNT(*) FROM attachment"),
        "users": one("SELECT COUNT(*) FROM app_user"),
        "entities": one("SELECT COUNT(*) FROM entity"),
        "journalEntries": one("SELECT COUNT(*) FROM journal_entry"),
    }


def main(db_path: str = "server/haa.db", out_dir: str = "docs/验收证据") -> int:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    conn = db.init(db_path)
    mode.apply_db_setting(conn)

    quality = service.data_quality(conn)
    chain = audit.verify(conn)
    eval_report = evaluation.run_suite()

    tmp = tempfile.mkdtemp()
    try:
        if db.is_postgres_target(db_path):
            backup_path = backup.backup(db_path, os.path.join(tmp, "backups"), keep_days=7)
        else:
            copy = os.path.join(tmp, "haa.db")
            shutil.copy(db_path, copy)
            backup_path = backup.backup(copy, os.path.join(tmp, "backups"), keep_days=7)
        backup_result = {"ok": backup_path.exists(), "file": backup_path.name,
                         "size": backup_path.stat().st_size}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    result = {
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "mode": mode.current(),
        "counts": counts(conn),
        "quality": quality["summary"],
        "market": quality["market"],
        "auditChain": {"ok": chain["ok"], "total": chain["total"]},
        "evaluation": {"passed": eval_report["passed"], "total": eval_report["total"]},
        "backup": backup_result,
        "tests": run_tests(),
    }
    conn.close()

    result["status"] = "pass" if all([
        result["auditChain"]["ok"],
        result["evaluation"]["passed"] == result["evaluation"]["total"],
        result["backup"]["ok"],
        result["tests"]["passed"],
    ]) else "fail"

    (out / "readiness.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# 技术验收证据", "",
        f"生成时间：{result['generatedAt']}　运行模式：{result['mode']}", "",
        "| 检查项 | 结果 | 证据 |", "| --- | --- | --- |",
        f"| 单元测试 | {'通过' if result['tests']['passed'] else '失败'} | {result['tests']['count']} 条 |",
        f"| 工具评测 | {'通过' if result['evaluation']['passed'] == result['evaluation']['total'] else '失败'} | {result['evaluation']['passed']}/{result['evaluation']['total']} |",
        f"| 审计链 | {'通过' if result['auditChain']['ok'] else '失败'} | {result['auditChain']['total']} 条 |",
        f"| 备份 | {'通过' if result['backup']['ok'] else '失败'} | {result['backup'].get('file','')} |",
        f"| 数据质量 | {'通过' if result['quality']['issues'] == 0 else '有缺口'} | {result['quality']['issues']} 个关系待补 |",
        f"| 关系数 | — | {result['counts']['relations']} |",
        f"| 附件数 | — | {result['counts']['attachments']} |",
        "", f"总体：{'通过' if result['status'] == 'pass' else '未通过'}", "",
    ]
    (out / "readiness.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
