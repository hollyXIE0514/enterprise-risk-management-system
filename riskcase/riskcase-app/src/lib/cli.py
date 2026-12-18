# src/lib/cli.py
"""RiskCase CLI 壳（Task 11）：analyze / ask / REPL 三入口。

壳纪律（控制器 2026-12-01 裁定 1/4）：本模块只做参数分发、表单/数据装载
与结果打印，不含任何业务逻辑——敞口判断、相似度评分、采纳分流、检索、
LLM、核验全部在 analyze / similarity / qa / verify / retrieval。红线线值
仅直读 similarity.RED_LINES 常量做展示，不做任何判定计算。测试注入替身
即禁真调（test_cli.py monkeypatch analyze.run_analysis / qa.answer）。

版本登记（改动在此追加，不改历史行）：
- v1（2026-12-03，Task 11）：初版 main(argv) + analyze/ask/REPL。
  - analyze <form.yaml>：load_form（YAML → CompanyForm；顶层 user_provided /
    demo_assumptions 标记键放行剥离，未知字段报错不静默——fail-honest，
    字段名打错静默丢弃等于伪造数据）→ run_analysis → 六段打印：敞口判断
    （方向/红线/C1C2 现算/红线线值）→ 可参照清单（band/总分/红线/理由）
    → 不可参照清单（反面教材理由含 C1/C2 数值）→ 行业背景备查 → 分析建议
    → 缺口声明。清单理由串原样透传（analyze._reason 确定性拼接，不过 LLM）。
  - ask "<问题>"：qa.answer → 回答/来源/缺口打印。向量库惰性装载：
    vector_store/ 缺失或打开失败 → collection=None 退结构化单路并 stderr
    提示（fail-honest，不假装两路都在）。
  - 无参数进 REPL：`问> ` 提示，exit / quit 退出，逐问复用 ask 打印。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from src.lib import analyze, qa, report, vstore
from src.lib.analyze import CompanyForm
from src.lib.data_store import load_all

REPL_PROMPT = "问> "
EXIT_WORDS = ("exit", "quit")

_LINE = "=" * 64
_THIN = "-" * 64

# 表单 YAML 顶层允许的非表单标记键（demo 口径声明，不进 CompanyForm）
_FORM_MARKER_KEYS = {"user_provided", "demo_assumptions"}


# ---------------------------------------------------------------------------
# 表单装载（纯装载，不做任何字段加工/插补）
# ---------------------------------------------------------------------------

def load_form(path: str) -> CompanyForm:
    """演示表单 YAML → CompanyForm。

    顶层标记键（user_provided / demo_assumptions）放行剥离；未知键报错
    （fail-honest）；缺填/类型不符由 CompanyForm 校验兜底。
    """
    payload = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"表单文件须是 YAML 映射：{path}")
    unknown = sorted(set(payload) - set(CompanyForm.model_fields) - _FORM_MARKER_KEYS)
    if unknown:
        raise ValueError(f"表单含未知字段：{'、'.join(unknown)}"
                         f"（表单字段外的合法键仅 {'、'.join(sorted(_FORM_MARKER_KEYS))} 标记）")
    return CompanyForm(**{k: payload[k] for k in CompanyForm.model_fields if k in payload})


# ---------------------------------------------------------------------------
# analyze / ask 打印（渲染在 src/lib/report.py：双读者模板，结论同源）
# ---------------------------------------------------------------------------

def _print_analysis(result: dict, audience: str = "analyst") -> None:
    print(report.render_report(result, audience))


def _print_answer(result: dict) -> None:
    print(_THIN)
    print("【回答】")
    print((result.get("answer") or "").strip() or "暂无数据")
    sources = result.get("sources") or []
    print(f"\n【来源】（{len(sources)} 条已核验出处）")
    for s in sources:
        print(f"- {s}")
    gaps = result.get("data_gaps") or []
    print(f"\n【缺口声明】（{len(gaps)} 条）")
    for g in gaps:
        print(f"- {g}")
    if not gaps:
        print("- （无缺口）")


# ---------------------------------------------------------------------------
# 资源装载与子命令
# ---------------------------------------------------------------------------

def _load_collection():
    """向量库惰性装载（壳的 I/O 装配）。

    vector_store/ 未重建 → None：问答退结构化单路，stderr 提示。
    """
    handle = vstore.load()
    if handle is None:
        print("[提示] 向量库未重建（vector_store/ 缺失），问答仅走结构化检索"
              "（公告原文路不可用）", file=sys.stderr)
    return handle


def _cmd_analyze(form_path: str, audience: str | None = None) -> int:
    if audience is None:  # 交互式选择读者身份（2026-12-03 负责人需求）
        try:
            choice = input("请选择报告读者：[1] 专业金融分析师 "
                           "[2] 企业管理者（回车默认 1）：").strip()
        except (EOFError, OSError):
            choice = ""  # 非交互环境（pytest 捕获 stdin 等）默认专业版
        audience = "boss" if choice == "2" else "analyst"
    if not Path(form_path).exists():
        print(f"[错误] 表单文件不存在：{form_path}", file=sys.stderr)
        return 2
    try:
        form = load_form(form_path)
    except (ValueError, ValidationError) as exc:
        print(f"[错误] 表单装载失败：{exc}", file=sys.stderr)
        return 2
    result = analyze.run_analysis(form, load_all("data"), audience=audience)
    _print_analysis(result, audience)
    return 0


def _cmd_ask(question: str) -> int:
    _print_answer(qa.answer(question, load_all("data"), collection=_load_collection()))
    return 0


def _repl() -> int:
    store = load_all("data")
    collection = _load_collection()
    print("RiskCase 套保风险案例问答（REPL）｜输入问题回车提问，exit / quit 退出")
    while True:
        try:
            question = input(REPL_PROMPT).strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见。")
            return 0
        if not question:
            continue
        if question.lower() in EXIT_WORDS:
            print("再见。")
            return 0
        _print_answer(qa.answer(question, store, collection=collection))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if not args:  # 无参数进 REPL（裁定 1）
        return _repl()
    parser = argparse.ArgumentParser(
        prog="python -m src.lib.cli",
        description="RiskCase 套保风险案例 CLI：表单分析 / 案例问答 / 交互问答")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{analyze,ask}")
    p_a = sub.add_parser("analyze", help="企业表单分析：敞口判断、可参照/不可参照清单、建议、缺口")
    p_a.add_argument("form", help="企业表单 YAML 路径（如 data/demo_form.yaml）")
    p_a.add_argument("--audience", choices=("analyst", "boss"), default=None,
                     help="报告读者身份：analyst=专业金融分析师（默认），boss=企业管理者；"
                          "缺省时交互询问")
    p_q = sub.add_parser("ask", help="案例问答：回答、来源、缺口声明")
    p_q.add_argument("question", help="问题文本")
    ns = parser.parse_args(args)
    if ns.command == "analyze":
        return _cmd_analyze(ns.form, ns.audience)
    return _cmd_ask(ns.question)


if __name__ == "__main__":
    sys.exit(main())
