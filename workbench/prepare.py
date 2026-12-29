"""Build the two native Vue bundles when sources have changed."""
import os
import shutil
import subprocess
import sys

from .archive import HOME, ROOT


def build(project, dest, pages):
    source = ROOT / project / "frontend"
    inputs = [p for p in source.iterdir() if p.is_file()]
    if project == "orchestrator":
        inputs.extend(ROOT/"derivative/frontend"/name for name in ("app.js", "decision.js", "index.html", "styles.css"))
    for folder in ("src", "public"):
        inputs.extend(p for p in (source/folder).rglob("*") if p.is_file())
    if (all((dest/p).is_file() for p in pages) and (dest/"assets").is_dir()
            and max(p.stat().st_mtime_ns for p in inputs) <= (dest/"index.html").stat().st_mtime_ns):
        return
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("缺少 npm，请先安装 Node.js 22.12 或更高版本")
    vite = source/"node_modules/.bin"/("vite.cmd" if os.name=="nt" else "vite")
    if not vite.exists() or (project == "orchestrator" and not (source/"node_modules/pdfjs-dist/build/pdf.mjs").is_file()):
        subprocess.run([npm, "install", "--no-save", "--ignore-scripts", "--no-audit", "--no-fund",
                        "--registry=https://registry.npmjs.org", "--replace-registry-host=always",
                        "--cache", ".npm-cache"], cwd=source, check=True)
    subprocess.run([npm,"run","build","--","--outDir",str(dest),"--emptyOutDir=false"],
                   cwd=source, check=True)


if __name__ == "__main__":
    build("orchestrator", ROOT/"orchestrator/frontend/dist", ["index.html"])
    build("derivreport", HOME/"report-static", ["index.html","editor.html","login.html","verify.html"])
    sys.path.insert(0,str(HOME/"packages"))
    try:
        import pymongo, redis, typst, uvicorn
        import docx, openpyxl  # 套期会计披露 Word / Excel 导出
        from langgraph.checkpoint.sqlite import SqliteSaver
    except ImportError as exc:
        raise SystemExit(f"{exc}，请按 workbench/README.md 安装工作台依赖") from exc
