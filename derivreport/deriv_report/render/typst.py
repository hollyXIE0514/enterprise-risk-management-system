"""render/typst.py：Typst 排版后端（v6 · P2：Document Model 驱动）。

分工：
- `doc_builder` 决定"写什么"（结构化块 + 图/表 + 编号）；
- `typst_emit` 决定"怎么排"（块 → .typ 源码，数值变成函数调用）；
- 本模块负责数据抽取（data.json）、编译（`--root`/超时/`SOURCE_DATE_EPOCH`/缓存）与归档。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from ..config import settings
from ..contracts.doc_model import DocModel
from ..contracts.logical import LogicalView, ValueWithMeta
from ..contracts.result import CHAPTER_TITLES
from .doc_builder import CHAPTER_FIGURES, build_doc_model
from .formatter import format_numeric, format_numeric_plain
from .inline import escape_string as _escape_string
from .inline import escape_typst, parse_segments
from .numbering import Numbering
from .placeholders import PlaceholderResolver
from .typst_emit import emit_segment, emit_typst

REPORT_TITLE = "衍生品风险管理方案报告"


# ---------------------------------------------------------------------------
# 结果对象
# ---------------------------------------------------------------------------


@dataclass
class TypstCompileResult:
    ok: bool
    elapsed_ms: int
    log: list[str] = field(default_factory=list)
    pdf: Path | None = None
    cached: bool = False


@dataclass
class TypstRenderResult:
    ok: bool
    doc: DocModel
    typ_source: str
    data: dict
    pdf: Path | None
    workdir: Path
    elapsed_ms: int
    log: list[str] = field(default_factory=list)
    cached: bool = False


# ---------------------------------------------------------------------------
# 数据表（data.json）
# ---------------------------------------------------------------------------


def _vm_dict(vm: ValueWithMeta) -> dict[str, Any]:
    """ValueWithMeta → data.json 条目（display 由 formatter 统一生成）。"""
    return {
        "display": format_numeric(vm),
        "display_num": format_numeric_plain(vm),
        "raw": str(vm.value),
        "unit": vm.unit,
        "display_unit": vm.display_unit,
        "precision": vm.display_precision,
        "source": vm.source_type.value,
        "ref": vm.source_ref,
        "as_of": vm.as_of,
    }


def build_data(view: LogicalView, *, report_date: str, task_id: str | None = None) -> dict[str, Any]:
    """把逻辑视图抽成 Typst 侧只读数据表（六命名空间）。

    `task_id` 是本报告的任务号；上游包的 `meta.task_id` 单独保留为 `upstream_task_id`。
    """
    resolver = PlaceholderResolver(
        view,
        constants={"REPORT_DATE": report_date, "COMPANY": view.company_profile.company_name},
    )

    model: dict[str, dict[str, Any]] = {
        rid: {fname: _vm_dict(vm) for fname, vm in fields.items()}
        for rid, fields in resolver.mr.items()
    }

    # 合约条款：P1 用伪运行号承载，保证表格里也没有裸数字
    contract: dict[str, Any] = {}
    ct = view.contract_terms
    for fname in ("notional_quantity", "tenor_years"):
        vm = getattr(ct, fname, None)
        if isinstance(vm, ValueWithMeta):
            contract[fname] = _vm_dict(vm)
    for leg in ct.legs:
        for fname in ("strike", "premium_per_unit", "notional"):
            vm = getattr(leg, fname, None)
            if isinstance(vm, ValueWithMeta):
                contract[f"{leg.side}_{leg.option_type}_{fname}".lower()] = _vm_dict(vm)
    model["__contract__"] = contract

    cases: dict[str, dict[str, Any]] = {}
    for cid, rec in resolver.cases.items():
        item: dict[str, Any] = {
            "event_name": rec.event_name or cid,
            "industry": rec.industry or "",
            "risk_type": rec.risk_type or "",
            "shock_direction": rec.shock_direction or "",
            "outcome": rec.outcome or "",
        }
        if isinstance(rec.shock_magnitude, ValueWithMeta):
            item["shock_magnitude"] = _vm_dict(rec.shock_magnitude)
        cases[cid] = item

    snaps: dict[str, dict[str, Any]] = {}
    for sid, snap in resolver.snap.items():
        item: dict[str, Any] = {"as_of": snap.as_of.isoformat()}
        for fname in ("spot_price", "futures_price", "historical_volatility", "implied_volatility"):
            vm = getattr(snap, fname, None)
            if isinstance(vm, ValueWithMeta):
                item[fname] = _vm_dict(vm)
        for fname, vm in snap.price_stats.items():
            if isinstance(vm, ValueWithMeta):
                item[fname] = _vm_dict(vm)
        snaps[sid] = item

    facts: dict[str, dict[str, Any]] = {}
    for fid, fact in resolver.facts.items():
        entry = _vm_dict(fact.value)
        entry["field"] = fact.field
        entry["period"] = fact.period or ""
        facts[fid] = entry

    ctx: dict[str, dict[str, Any]] = {}
    for ev_id, item in resolver.ctx.items():
        ctx[ev_id] = {
            "title": item.title or "",
            "publisher": item.publisher or "",
            "published_at": item.published_at or "",
        }

    return {
        "meta": {
            "task_id": task_id or view.meta.task_id,
            "upstream_task_id": view.meta.task_id,
            "report_title": REPORT_TITLE,
            "company": view.company_profile.company_name,
            "case_bundle_id": view.case_bundle_id,
            "derivative_bundle_id": view.derivative_bundle_id,
            "report_date": report_date,
        },
        "model": model,
        "case": cases,
        "snap": snaps,
        "facts": facts,
        "static": {
            "REPORT_DATE": {"display": report_date},
            "COMPANY": {"display": view.company_profile.company_name},
            "CONFIDENTIAL": {"display": "机密"},
            # 合约到期日：日期属于元数据，走引用而非正文手写
            "EXPIRY_DATE": {"display": view.contract_terms.expiration_date or ""},
        },
        "ctx": ctx,
    }


# ---------------------------------------------------------------------------
# 兼容层：claims 文本 → typst 片段
# ---------------------------------------------------------------------------


def render_claim_text(text: str) -> str:
    """claims 文本 → Typst 正文（占位符变函数调用）。"""
    from ..contracts.doc_model import Segment

    return "".join(emit_segment(Segment(**seg), None) for seg in parse_segments(text or ""))


# ---------------------------------------------------------------------------
# 资产（图表 SVG）
# ---------------------------------------------------------------------------


def _decode_svg(data_uri: str) -> bytes | None:
    prefix = "data:image/svg+xml;base64,"
    if not data_uri or not data_uri.startswith(prefix):
        return None
    try:
        return base64.b64decode(data_uri[len(prefix) :])
    except (ValueError, TypeError):
        return None


def write_assets(view: LogicalView, assets_dir: Path, *, edition: str = "detailed") -> dict[str, str]:
    """生成图表 SVG，返回 {chart_id: 相对路径}。失败不阻断排版。"""
    assets_dir.mkdir(parents=True, exist_ok=True)
    from ..report_spec import REPORT_EDITION_LITE, normalize_edition

    if normalize_edition(edition) == REPORT_EDITION_LITE:
        from .lite import write_lite_assets

        return write_lite_assets(view, assets_dir)
    mapping: dict[str, str] = {}
    from ..claims.research import enabled
    if enabled(view):
        from .research import CAPTIONS, figure
        for ch in CAPTIONS:
            svg = _decode_svg(figure(view, ch))
            if not svg:
                raise ValueError("研究插图生成失败 "+ch)
            name = "fig_"+ch.lower()+".svg"
            (assets_dir/name).write_bytes(svg)
            mapping[ch] = "assets/"+name
        return mapping
    for chapter_id, (fn, chart_id, _cap) in CHAPTER_FIGURES.items():
        try:
            uri = fn(view)
        except Exception:  # 图表是锦上添花，失败留给编译期告警
            continue
        svg = _decode_svg(uri)
        if not svg:
            continue
        (assets_dir / f"{chart_id}.svg").write_bytes(svg)
        mapping[chapter_id] = f"assets/{chart_id}.svg"
    return mapping


# ---------------------------------------------------------------------------
# 文档生成
# ---------------------------------------------------------------------------


def build_typ_source(
    view: LogicalView,
    claims: list[dict],
    *,
    task_id: str,
    report_date: str,
    draft: bool = True,
    assets: dict[str, str] | None = None,
    data: dict | None = None,
    doc: DocModel | None = None,
    report_edition: str = "detailed",
) -> str:
    """组装完整 report.typ（从 Document Model 派生）。"""
    data = data or build_data(view, report_date=report_date, task_id=task_id)
    doc = doc or build_doc_model(
        view, claims, task_id=task_id, report_date=report_date, data=data,
        report_edition=report_edition,
    )
    numbering = Numbering(labels=dict(doc.numbering))
    return emit_typst(doc, draft=draft, report_title=REPORT_TITLE, numbering=numbering)


# ---------------------------------------------------------------------------
# 编译
# ---------------------------------------------------------------------------


def typst_command(binary: str) -> list[str]:
    if binary == "python:typst":
        import sys
        return [sys.executable, "-B", "-X", "utf8", str(Path(__file__).with_name("typst_cli.py"))]
    return [binary]


def resolve_typst_bin() -> str:
    """定位 typst 可执行文件：配置 → 工作区 .tools → PATH。"""
    if settings.TYPST_BIN:
        return settings.TYPST_BIN
    for candidate in (
        Path.cwd() / ".tools" / "typst" / "typst.exe",
        Path.cwd() / ".tools" / "typst" / "typst",
    ):
        if candidate.exists():
            return str(candidate)
    found = shutil.which("typst") or shutil.which("typst.exe")
    if found:
        return found
    raise FileNotFoundError("未找到 typst 可执行文件；请设 TYPST_BIN 或安装到 .tools/typst/")


def _epoch_for(report_date: str) -> int:
    """固定 SOURCE_DATE_EPOCH，保证同源两次编译字节一致。"""
    try:
        parsed = date.fromisoformat(report_date)
    except (ValueError, TypeError):
        parsed = date.today()
    return int(datetime(parsed.year, parsed.month, parsed.day, tzinfo=timezone.utc).timestamp())


def _cache_key(workdir: Path) -> str:
    digest = hashlib.sha256()
    for rel in (
        "report.typ",
        "data.json",
        "theme.json",
        "template.typ",
        "components.typ",
        "lite_theme.typ",
    ):
        path = workdir / rel
        if path.exists():
            digest.update(rel.encode())
            digest.update(path.read_bytes())
    assets = workdir / "assets"
    if assets.is_dir():
        for svg in sorted(assets.glob("*.svg")):
            digest.update(svg.name.encode())
            digest.update(svg.read_bytes())
    return digest.hexdigest()[:32]


def compile_typst(
    workdir: Path,
    out_pdf: Path,
    *,
    report_date: str,
    pdf_standard: str | None = None,
    timeout: int | None = None,
    use_cache: bool | None = None,
) -> TypstCompileResult:
    """编译 report.typ → PDF（可选 PDF/A 标准、内容哈希缓存）。"""
    workdir = Path(workdir)
    out_pdf = Path(out_pdf)
    typ_path = workdir / "report.typ"
    if not typ_path.exists():
        return TypstCompileResult(False, 0, ["report.typ 不存在"], None)

    use_cache = settings.TYPST_CACHE if use_cache is None else use_cache
    cache_dir = workdir / ".cache"
    key = _cache_key(workdir) if use_cache else ""
    cache_file = cache_dir / f"{key}{'@a2b' if pdf_standard else ''}.pdf"

    if use_cache and cache_file.exists():
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cache_file, out_pdf)
        return TypstCompileResult(True, 0, ["cache hit"], out_pdf, cached=True)

    try:
        typst_bin = resolve_typst_bin()
    except FileNotFoundError as exc:
        return TypstCompileResult(False, 0, [str(exc)], None)

    cmd = [*typst_command(typst_bin), "compile", "--root", str(workdir)]
    if settings.TYPST_FONT_PATH:
        cmd.extend(["--font-path", settings.TYPST_FONT_PATH])
    if pdf_standard:
        cmd.extend(["--pdf-standard", pdf_standard])
    cmd.extend([str(typ_path), str(out_pdf)])

    env = os.environ.copy()
    env["SOURCE_DATE_EPOCH"] = str(_epoch_for(report_date))

    started = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout or settings.TYPST_TIMEOUT,
            cwd=str(workdir),
            env=env,
            encoding="utf-8",
            errors="replace",
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        log = [line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()]
        ok = proc.returncode == 0 and out_pdf.exists()
        if ok and use_cache:
            cache_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(out_pdf, cache_file)
        return TypstCompileResult(ok, elapsed_ms, log, out_pdf if ok else None)
    except subprocess.TimeoutExpired:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return TypstCompileResult(
            False, elapsed_ms, [f"编译超时（>{timeout or settings.TYPST_TIMEOUT}s）"], None
        )


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------


def prepare_workdir(workdir: Path) -> None:
    """复制模板库到工作目录（保证相对 import 与 json() 路径稳定）。"""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    tmpl_dir = Path(settings.TYPST_TEMPLATE_DIR)
    if not tmpl_dir.is_absolute():
        candidates = [Path.cwd() / tmpl_dir, Path(__file__).resolve().parents[2] / tmpl_dir]
        tmpl_dir = next((c for c in candidates if c.is_dir()), candidates[0])
    for name in ("template.typ", "components.typ", "lite_theme.typ", "theme.json"):
        src = tmpl_dir / name
        if not src.exists():
            raise FileNotFoundError(f"模板文件缺失: {src}")
        shutil.copy2(src, workdir / name)


def render_report(
    view: LogicalView,
    claims: list[dict],
    *,
    task_id: str,
    out_dir: Path,
    report_date: str | None = None,
    draft: bool = True,
    pdf_standard: str | None = None,
    doc: DocModel | None = None,
    sign: dict | None = None,
    report_edition: str = "detailed",
) -> TypstRenderResult:
    """一次完成：数据 → 文档模型 → 源码 → 图表 → 编译 → 归档。

    编译在 `TYPST_WORK_ROOT/<task_id>` 进行，产物再复制到 `out_dir`。
    """
    started = time.perf_counter()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report_date = report_date or view.market_snapshot.as_of.isoformat()

    work_root = Path(settings.TYPST_WORK_ROOT)
    if not work_root.is_absolute():
        work_root = Path.cwd() / work_root
    workdir = work_root / task_id
    workdir.mkdir(parents=True, exist_ok=True)

    prepare_workdir(workdir)
    data = build_data(view, report_date=report_date, task_id=task_id)
    doc = doc or build_doc_model(
        view, claims, task_id=task_id, report_date=report_date, data=data,
        report_edition=report_edition,
    )
    write_assets(view, workdir / "assets", edition=getattr(doc, "report_edition", report_edition))
    typ_source = emit_typst(
        doc,
        draft=draft,
        report_title=REPORT_TITLE,
        numbering=Numbering(labels=dict(doc.numbering)),
        sign=sign,
    )

    (workdir / "data.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (workdir / "report.typ").write_text(typ_source, encoding="utf-8")

    pdf_name = "report.pdf" if not pdf_standard else "report_a2b.pdf"
    compiled = compile_typst(
        workdir,
        workdir / pdf_name,
        report_date=report_date,
        pdf_standard=pdf_standard,
    )

    final_pdf = compiled.pdf
    if compiled.ok and compiled.pdf:
        final_pdf = out_dir / pdf_name
        try:
            shutil.copy2(compiled.pdf, final_pdf)
        except OSError:
            final_pdf = compiled.pdf
        for name in ("report.typ", "data.json"):
            src = workdir / name
            dst = out_dir / name
            if src.exists() and src != dst:
                try:
                    shutil.copy2(src, dst)
                except OSError:
                    pass

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return TypstRenderResult(
        ok=compiled.ok,
        doc=doc,
        typ_source=typ_source,
        data=data,
        pdf=final_pdf,
        workdir=workdir,
        elapsed_ms=elapsed_ms,
        log=compiled.log,
        cached=compiled.cached,
    )
