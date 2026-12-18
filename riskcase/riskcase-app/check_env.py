# check_env.py —— RiskCase 新环境自检脚本
"""逐项检查运行环境，每项打印 ✓ / ✗ / WARN 与修复命令。

用法：python check_env.py   （在 riskcase-app/ 下运行；任意 CWD 也可，路径锚本文件所在目录）
退出码：环境项全过 → 0；有任何 ✗ → 1（WARN 不计失败）。

检查项与严重级别：
- 硬项（✗ 计失败）：Python ≥ 3.10、七个依赖模块 import、DEEPSEEK_API_KEY。
- WARN 项（不计失败）：Ollama 服务可达、bge-m3 模型在位（仅问答向量路需要）、
  data/companies.json 与 vector_store/ 存在（数据不随 Git 分发，缺失属正常新装状态，
  程序对应行为是测试 skip / 问答退结构化单路，不是故障）。

密钥只检测存在性，不回显明文。Ollama 探测走标准库 urllib 的 /api/tags 接口，
不依赖 ollama 包是否装好（依赖是否装好由上面的 import 项单独判定）。
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

# ✓/✗/⚠ 在 GBK 管道下不可编码：输出流统一降级（不可编码字符→?），任何编码不崩。
# 模块导入即生效，直跑与被 import 调用都受保护。
try:
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
except (AttributeError, ValueError):
    pass

APP_ROOT = Path(__file__).resolve().parent

OLLAMA_HOST = "http://127.0.0.1:11434"
EMBED_MODEL = "bge-m3:latest"  # 与 src/lib/ingest.py 的 EMBED_MODEL 同源

# import 名 → pip 包名（import 名与包名不同的只有 yaml→PyYAML）
DEPENDENCIES = {
    "openai": "openai",
    "pydantic": "pydantic",
    "yaml": "PyYAML",
    "tenacity": "tenacity",
    "numpy": "numpy",
    "ollama": "ollama",
    "pdfplumber": "pdfplumber",
}

failures: list[str] = []


def report(ok: bool, label: str, detail: str = "", *, warn: bool = False) -> None:
    """打印单项结果；warn=True 时失败降级为 WARN 不计入 failures。"""
    if ok:
        print(f"  ✓  {label}" + (f"（{detail}）" if detail else ""))
    elif warn:
        print(f"  ⚠ WARN  {label}")
        print(f"       {detail}")
    else:
        print(f"  ✗  {label}")
        print(f"       {detail}")
        failures.append(label)


def check_python() -> None:
    v = sys.version_info
    ver = f"{v.major}.{v.minor}.{v.micro}"
    exe = sys.executable
    if v >= (3, 10):
        report(True, f"Python 版本 ≥ 3.10（当前 {ver}）", exe)
    else:
        report(False, f"Python 版本 ≥ 3.10（当前 {ver}，解释器 {exe}）",
               "升级 Python ≥ 3.10（建议 3.12 / 3.14）后再装依赖")


def check_dependencies() -> None:
    for import_name, pip_name in DEPENDENCIES.items():
        try:
            __import__(import_name)
        except ModuleNotFoundError:
            report(False, f"依赖模块 import：{import_name}",
                   f"缺包。安装到当前解释器：python -m pip install {pip_name}"
                   f"（或一次性 python -m pip install -r requirements.txt；"
                   f"若仍报 No module named，先 python -c \"import sys; print(sys.executable)\""
                   f" 确认 pip 装的是这个解释器——conda base 抢占 python 是高频坑）")
        else:
            report(True, f"依赖模块 import：{import_name}")


def _dotenv_values() -> dict[str, str]:
    """解析项目根 .env 的 KEY=VALUE 键值（供配置展示，不判失败）。"""
    vals: dict[str, str] = {}
    env_file = APP_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, _, v = line.partition("=")
                vals.setdefault(k.strip(), v.strip())
    return vals


def check_api_key() -> None:
    """环境变量优先、项目根 .env 兜底（与 src/lib/llm.py 的解析口径一致）。"""
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    source = "环境变量"
    if not key:
        env_file = APP_ROOT / ".env"
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("DEEPSEEK_API_KEY="):
                    key = line.split("=", 1)[1].strip()
                    source = f"{env_file.name} 文件"
                    break
    if key:
        report(True, "DEEPSEEK_API_KEY 已配置", f"来源：{source}；不回显明文")
    else:
        report(False, "DEEPSEEK_API_KEY 未配置",
               "复制 .env.example 为 .env 并填入真实 key（.env 已 gitignore 不会提交）；"
               "或设环境变量：Windows setx DEEPSEEK_API_KEY \"sk-...\" / "
               "macOS/Linux export DEEPSEEK_API_KEY=sk-...")


def check_llm_config() -> None:
    """显示生效的模型与服务配置（环境变量优先，.env 兜底）——信息项，不判失败。"""
    dot = _dotenv_values()
    model = os.environ.get("LLM_MODEL") or dot.get("LLM_MODEL") or "deepseek-chat（默认）"
    base = os.environ.get("LLM_BASE_URL") or dot.get("LLM_BASE_URL") or "https://api.deepseek.com（默认）"
    report(True, f"模型配置：{model}",
           f"服务地址：{base}（OpenAI 兼容协议；换服务改 .env 的 LLM_MODEL / LLM_BASE_URL）")


def check_ollama() -> None:
    """服务可达 + bge-m3 在位，均 WARN 级（仅问答向量路需要）。"""
    models: list[str] | None = None
    try:
        with urllib.request.urlopen(f"{OLLAMA_HOST}/api/tags", timeout=3) as resp:
            models = [m.get("name", "") for m in json.loads(resp.read()).get("models", [])]
    except Exception as exc:
        report(False, f"Ollama 服务可达（{OLLAMA_HOST}）",
               f"连不上（{exc.__class__.__name__}）。启动 Ollama 应用（Windows 任务栏有图标即服务在跑）；"
               f"未安装则到 https://ollama.com 下载。此项只影响问答的公告原文向量路，"
               f"结构化问答与 analyze 不受影响。", warn=True)
        return
    report(True, f"Ollama 服务可达（{OLLAMA_HOST}）",
           f"已登记模型 {len(models)} 个")

    if any(m == EMBED_MODEL or m.split(":")[0] == "bge-m3" for m in models):
        report(True, f"嵌入模型在位（{EMBED_MODEL}，1024 维，本地运行）")
    else:
        report(False, f"嵌入模型在位（{EMBED_MODEL}）",
               "模型未拉取。执行：ollama pull bge-m3（约 1.2 GB）。"
               "此项只影响公告入库（ingest）与问答向量路。", warn=True)


def check_data() -> None:
    companies = APP_ROOT / "data" / "companies.json"
    if companies.exists():
        report(True, "data/companies.json 存在", "案例库可装载，analyze/ask 可跑")
    else:
        report(False, "data/companies.json 存在",
               "数据文件未重建（data/*.json 不进 Git，团队内部数据）。"
               "测试将大量 skip（设计行为）；analyze/ask 会报「案例库为空」。"
               "向团队索取六个数据表放入 data/。", warn=True)

    vs = APP_ROOT / "vector_store"
    if vs.is_dir() and any(vs.iterdir()):
        report(True, "vector_store/ 存在", "问答向量路可用")
    else:
        report(False, "vector_store/ 存在",
               "向量库未重建（gitignore，可由 ingest 重建，需公告 PDF 语料 + Ollama bge-m3）。"
               "问答将退结构化单路并打印提示（设计行为）。", warn=True)


def main() -> int:
    print(f"RiskCase 环境自检｜项目根：{APP_ROOT}")
    print("说明：✗ 计失败的硬项；⚠ WARN 只影响部分功能、不计失败。\n")

    print("【Python 解释器】")
    check_python()
    print("\n【依赖模块】")
    check_dependencies()
    print("\n【DeepSeek API key】")
    check_api_key()
    print("\n【模型配置（信息项）】")
    check_llm_config()
    print("\n【Ollama（问答向量路，WARN 级）】")
    check_ollama()
    print("\n【数据文件（不随 Git 分发，WARN 级）】")
    check_data()

    print()
    if failures:
        print(f"结果：{len(failures)} 项未过 → {'、'.join(failures)}")
        print("按上面各 ✗ 项的修复命令处理后重跑 python check_env.py。")
        return 1
    print("结果：环境项全部通过（WARN 项不影响已声明范围的功能）。可以跑：")
    print("  python -m pytest src/tests -q")
    print("  python -m src.lib.cli analyze data/demo_form.yaml")
    print("  python -m src.lib.cli ask \"你的问题\"")
    return 0


if __name__ == "__main__":
    sys.exit(main())
