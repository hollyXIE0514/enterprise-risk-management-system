"""数据集发现：从 data/bundles/inbox 里找最新交付的数据集。

约定（见 data/bundles/README.md）：
- 一个数据集一个目录，目录名即 dataset_id；
- 目录内固定四个文件：case_bundle.json / derivative_bundle.json / report_meta.json / manifest.json。

这里不写死任何 dataset_id，避免升级版本后兜底路径失效。
"""

from __future__ import annotations

from pathlib import Path

INBOX = Path("data/bundles/inbox")

CASE_FILE = "case_bundle.json"
DERIV_FILE = "derivative_bundle.json"
META_FILE = "report_meta.json"
MANIFEST_FILE = "manifest.json"


def is_dataset(path: Path) -> bool:
    return path.is_dir() and (path / CASE_FILE).exists() and (path / DERIV_FILE).exists()


def list_datasets(inbox: Path | None = None) -> list[Path]:
    """按修改时间倒序返回合法数据集目录。"""
    base = inbox or INBOX
    if not base.exists():
        return []
    dirs = [p for p in base.iterdir() if is_dataset(p)]
    return sorted(dirs, key=lambda p: p.stat().st_mtime, reverse=True)


def latest_dataset(inbox: Path | None = None) -> Path | None:
    dirs = list_datasets(inbox)
    return dirs[0] if dirs else None


def case_bundle_path(dataset: Path) -> Path:
    return dataset / CASE_FILE


def derivative_bundle_path(dataset: Path) -> Path:
    return dataset / DERIV_FILE
