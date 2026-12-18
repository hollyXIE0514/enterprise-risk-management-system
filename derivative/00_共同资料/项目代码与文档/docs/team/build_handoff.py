"""Render role guides and package one audited local Git baseline.

Usage:
    python docs/team/build_handoff.py render
    python docs/team/build_handoff.py check
    python docs/team/build_handoff.py package
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEAM = ROOT / "docs" / "team"
ROLES = ("riskcase", "derivreport", "derivative", "integration")
RECIPIENTS = ("riskcase", "derivreport", "integration")
FORBIDDEN_PARTS = {".git", ".venv", ".uv-cache", "node_modules", "runtime", "dist", "__pycache__"}
FORBIDDEN_SUFFIXES = {".pem", ".p12", ".pfx", ".key"}


def run(*args: str) -> str:
    result = subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8")
    return result.stdout.strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_blob_sha256(name: str) -> str:
    blob = subprocess.run(
        ["git", "show", f"HEAD:{name}"], cwd=ROOT, check=True, capture_output=True
    ).stdout
    return hashlib.sha256(blob).hexdigest()


def require_inside(path: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(ROOT):
        raise ValueError(f"path outside project: {path}")
    return resolved


def role_files(role: str) -> tuple[Path, Path, Path]:
    folder = TEAM / "roles" / role
    return (folder / "README.md", folder / "PROGRESS.md", folder / "README.html")


def reading_files(readme: Path, progress: Path, html: Path, allowed: set[Path]) -> list[Path]:
    selected = {readme, progress, html, ROOT / "AGENTS.md", ROOT / "infra" / "README.md"}
    for document in (readme, progress):
        for target in re.findall(r"\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
            if target.startswith(("http://", "https://", "#")):
                continue
            relative = target.split("#", 1)[0]
            if not relative:
                continue
            linked = require_inside(document.parent / relative)
            if not linked.is_file():
                raise FileNotFoundError(linked)
            selected.add(linked)
    if not selected <= allowed:
        raise ValueError(f"reading copy references untracked files: {selected - allowed}")
    return sorted(selected)


def render() -> None:
    css = require_inside(TEAM / "handoff.css")
    for role in ROLES:
        readme, progress, html = role_files(role)
        for source in (readme, progress):
            if not source.is_file():
                raise FileNotFoundError(source)
        require_inside(html)
        run(
            "pandoc", "--from=gfm", "--standalone", "--embed-resources",
            "--metadata=lang:zh-CN", f"--css={css}",
            str(readme), str(progress), "-o", str(html),
        )
        print(f"rendered {html.relative_to(ROOT)}")


def check() -> None:
    assert Path(run("git", "rev-parse", "--show-toplevel")).resolve() == ROOT
    required_headers = ("状态与顺序", "前置条件", "具体工作", "本步交付物", "验收证据", "下一步接收人")
    for role in ROLES:
        readme, progress, html = role_files(role)
        for path in (readme, progress, html):
            if not path.is_file():
                raise FileNotFoundError(path)
        source = readme.read_text(encoding="utf-8")
        snapshot = progress.read_text(encoding="utf-8")
        page = html.read_text(encoding="utf-8")
        if any(header not in source for header in required_headers):
            raise ValueError(f"missing plan column: {readme}")
        if source.count("☐ ") < 5:
            raise ValueError(f"too few checkable steps: {readme}")
        if "2026-11-05" not in snapshot or "尚未完成" not in snapshot:
            raise ValueError(f"missing dated status/limitations: {progress}")
        if "<html" not in page or "<table" not in page or "☐" not in page:
            raise ValueError(f"invalid rendered guide: {html}")
        rendered = run(
            "pandoc", "--from=gfm", "--standalone", "--embed-resources",
            "--metadata=lang:zh-CN", f"--css={TEAM / 'handoff.css'}",
            str(readme), str(progress),
        )
        if page.strip() != rendered:
            raise ValueError(f"stale HTML: {html}")
        for document in (readme, progress):
            for target in re.findall(r"\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
                if target.startswith(("http://", "https://", "#")):
                    continue
                relative = target.split("#", 1)[0]
                if not relative:
                    continue
                linked = require_inside(document.parent / relative)
                if not linked.exists():
                    raise FileNotFoundError(f"{document.relative_to(ROOT)} -> {target}")
        print(f"checked {role}: plan, snapshot, HTML, links")


def tracked_paths() -> list[Path]:
    raw = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True
    ).stdout
    names = [item.decode("utf-8") for item in raw.split(b"\0") if item]
    paths = []
    for name in names:
        relative = Path(name)
        if any(part in FORBIDDEN_PARTS for part in relative.parts):
            raise ValueError(f"forbidden tracked path: {name}")
        if relative.name.startswith(".env") or relative.suffix.lower() in FORBIDDEN_SUFFIXES:
            raise ValueError(f"possible secret file: {name}")
        path = require_inside(ROOT / relative)
        if not path.is_file():
            raise FileNotFoundError(path)
        paths.append(path)
    return paths


def package() -> None:
    check()
    if run("git", "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("working tree is not clean; review and commit project files first")
    commit = run("git", "rev-parse", "HEAD")
    branch = run("git", "branch", "--show-current")
    if not branch:
        raise ValueError("a named branch is required for a clonable bundle")
    paths = tracked_paths()
    output = require_inside(ROOT / "runtime" / "handoff" / commit[:12])
    output.mkdir(parents=True, exist_ok=False)
    bundle = output / "project-baseline.bundle"
    run("git", "bundle", "create", str(bundle), branch)
    run("git", "bundle", "verify", str(bundle))
    bundle_hash = sha256(bundle)

    baseline_manifest = {
        "version": 1,
        "commit": commit,
        "branch": branch,
        "bundle": bundle.name,
        "bundle_sha256": bundle_hash,
        "tracked_hash_basis": "SHA-256 of canonical Git blob bytes",
        "tracked_files": {
            name: git_blob_sha256(name)
            for path in paths
            for name in (str(path.relative_to(ROOT)).replace("\\", "/"),)
        },
        "excludes": [".git working metadata", ".venv", ".uv-cache", "node_modules", "runtime", "dist", ".env"],
    }
    manifest_path = output / "baseline-manifest.json"
    manifest_path.write_text(json.dumps(baseline_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    zip_hashes = {}
    for role in RECIPIENTS:
        readme, progress, html = role_files(role)
        documents = reading_files(readme, progress, html, set(paths))
        members = {str(path.relative_to(ROOT)).replace("\\", "/"): path for path in documents}
        start = (
            f"Role: {role}\nBaseline commit: {commit}\n"
            "1. Obtain project-baseline.bundle and baseline-manifest.json from the project owner.\n"
            "2. Verify the bundle SHA-256 against baseline-manifest.json.\n"
            f"3. Clone with: git clone --branch {branch} project-baseline.bundle project\n"
            "4. Work from the common baseline; return a branch/commits and DELIVERY.md.\n"
            "The personal ZIP includes referenced reading files; develop from the common Git baseline.\n"
        )
        personal_manifest = {
            "version": 1,
            "role": role,
            "baseline_commit": commit,
            "bundle_sha256": bundle_hash,
            "files": {name: sha256(path) for name, path in members.items()},
        }
        zip_path = output / f"{role}-handoff.zip"
        with zipfile.ZipFile(zip_path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, path in members.items():
                archive.write(path, arcname=name)
            archive.writestr("START_HERE.txt", start)
            archive.writestr("MANIFEST.json", json.dumps(personal_manifest, ensure_ascii=False, indent=2) + "\n")
        zip_hashes[zip_path.name] = sha256(zip_path)
    (output / "packages-sha256.json").write_text(
        json.dumps(zip_hashes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"packaged {commit[:12]} in {output}")
    print(f"tracked files: {len(paths)}, personal ZIPs: {len(zip_hashes)}")


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in {"render", "check", "package"}:
        raise SystemExit("usage: build_handoff.py render|check|package")
    {"render": render, "check": check, "package": package}[sys.argv[1]]()


if __name__ == "__main__":
    main()
