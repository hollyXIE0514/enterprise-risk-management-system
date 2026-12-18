"""render/page_map.py：块 → 页码映射（P3）。

原理：`typst_emit` 给每个块写入零宽 `#metadata((id, kind)) <blk-id>`，
编译后用**一次** `typst eval --in report.typ` 查询全部 metadata 的物理页码。

用途：编辑视图点击某段 → 跳到印刷预览对应页；印刷版反查块号。
"""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..config import settings
from .typst import resolve_typst_bin, typst_command

#: 不依赖字符串字面量的查询式（避免命令行引号被吞）
QUERY_EXPR = (
    "query(metadata)"
    ".filter(m => type(m.value) == array)"
    ".map(m => (id: m.value.at(0), kind: m.value.at(1), page: m.location().page()))"
)


@dataclass
class PageMapResult:
    ok: bool
    pages: dict[str, int] = field(default_factory=dict)
    kinds: dict[str, str] = field(default_factory=dict)
    elapsed_ms: int = 0
    log: list[str] = field(default_factory=list)


def build_page_map(workdir: Path, typ_name: str = "report.typ") -> PageMapResult:
    """编译文档并取回 {block_id: page}。失败不抛错，交由调用方降级。"""
    workdir = Path(workdir)
    typ_path = workdir / typ_name
    if not typ_path.exists():
        return PageMapResult(False, log=[f"{typ_path} 不存在"])

    try:
        typst_bin = resolve_typst_bin()
    except FileNotFoundError as exc:
        return PageMapResult(False, log=[str(exc)])

    cmd = [*typst_command(typst_bin), "eval", "--in", str(typ_path), "--format", "json", QUERY_EXPR]
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=settings.TYPST_TIMEOUT,
            cwd=str(workdir),
            encoding="utf-8",
            errors="replace",
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return PageMapResult(
            False, elapsed_ms=int((time.perf_counter() - started) * 1000), log=[str(exc)]
        )

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    if proc.returncode != 0:
        log = [line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()]
        return PageMapResult(False, elapsed_ms=elapsed_ms, log=log or ["typst eval 失败"])

    try:
        rows = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return PageMapResult(False, elapsed_ms=elapsed_ms, log=[f"JSON 解析失败: {exc}"])

    pages: dict[str, int] = {}
    kinds: dict[str, str] = {}
    for row in rows:
        block_id = row.get("id")
        page = row.get("page")
        if isinstance(block_id, str) and isinstance(page, int):
            pages[block_id] = page
            kinds[block_id] = str(row.get("kind", ""))

    return PageMapResult(True, pages=pages, kinds=kinds, elapsed_ms=elapsed_ms)


def missing_blocks(block_ids: list[str], pages: dict[str, int]) -> list[str]:
    """哪些块没有拿到页码（供自检/告警）。"""
    return [bid for bid in block_ids if bid not in pages]


def write_page_map(workdir: Path, result: PageMapResult) -> Path:
    """落盘 `page_map.json`，随产物归档。"""
    path = Path(workdir) / "page_map.json"
    payload = {
        "ok": result.ok,
        "elapsed_ms": result.elapsed_ms,
        "pages": result.pages,
        "kinds": result.kinds,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
