"""rules/bundle.py：上游包哈希绑定（E09，三时点校验）。

锁定关系：报告一旦生成，就绑定当时两个上游包的 sha256。
- 进入编辑时记下；
- 每次保存比对；
- 发布前终检。

任一时刻不一致 → `STALE_BUNDLE`：必须重生成，而不是让用户改一份"数字对不上上游"的报告。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


class StaleBundleError(Exception):
    """上游包已变化，当前报告失效。"""


@dataclass
class BundleSeal:
    case_sha256: str
    derivative_sha256: str
    sealed_at: str

    def to_dict(self) -> dict:
        return {
            "case_sha256": self.case_sha256,
            "derivative_sha256": self.derivative_sha256,
            "sealed_at": self.sealed_at,
        }


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def seal_bundle(case_path: str | Path, derivative_path: str | Path) -> BundleSeal:
    """生成时封存：记录两个包的哈希与时间。"""
    return BundleSeal(
        case_sha256=_sha256_file(Path(case_path)),
        derivative_sha256=_sha256_file(Path(derivative_path)),
        sealed_at=datetime.now(timezone.utc).isoformat(),
    )


def verify_seal(seal: dict | None, case_path: str | Path, derivative_path: str | Path) -> list[str]:
    """校验封存哈希是否仍与磁盘一致；返回差异说明（空 = 一致）。"""
    if not seal:
        return ["缺少 bundle 封存记录（E09）"]

    problems: list[str] = []
    if seal.get("case_sha256") != _sha256_file(Path(case_path)):
        problems.append("case bundle 已变化")
    if seal.get("derivative_sha256") != _sha256_file(Path(derivative_path)):
        problems.append("derivative bundle 已变化")
    return problems


def verify_or_raise(seal: dict | None, case_path: str | Path, derivative_path: str | Path) -> None:
    problems = verify_seal(seal, case_path, derivative_path)
    if problems:
        raise StaleBundleError("；".join(problems))


def load_seal_from_task(task_doc: dict | None) -> dict | None:
    """从 Mongo 的任务文档里取封存记录（兼容 JSON 字符串）。"""
    if not task_doc:
        return None
    seal = task_doc.get("bundle_seal")
    if isinstance(seal, str):
        try:
            return json.loads(seal)
        except json.JSONDecodeError:
            return None
    return seal if isinstance(seal, dict) else None
