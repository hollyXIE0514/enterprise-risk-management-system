"""Local end-to-end exercise. Run from any directory with the supplied launcher."""
import argparse
import os
import sys
from pathlib import Path
from datetime import datetime
from importlib.metadata import version
import traceback

ROOT = Path(__file__).resolve().parent


def main():
    sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="本机仿真。默认保留冻结期货回归案例。")
    parser.add_argument("--comparison", action="store_true", help="运行多方案报告，默认不建账")
    parser.add_argument("--select", help="明确指定 protection / premium / liquidity / BASELINE 或本轮展示的完整方案编号")
    parser.add_argument("--no-garch", action="store_true")
    parser.add_argument("--online",action="store_true",help="使用已核验的在线测算请求生成研究报告")
    parser.add_argument("--model-writing",action="store_true",help="使用根目录 .env 的模型配置撰写报告正文")
    parser.add_argument("--report-edition", choices=("detailed", "lite"), default="detailed",
                        help="报告版本：detailed 详细版（默认）/ lite 精炼版（模板 v0.2）")
    parser.add_argument("--source-run")
    parser.add_argument("--expect")
    parser.add_argument("--no-pause", action="store_true")
    args = parser.parse_args()
    if not args.comparison and (args.select or args.no_garch or args.source_run or args.expect):
        parser.error("新版选项需与 --comparison 同用")
    if bool(args.source_run) != bool(args.expect):
        parser.error("网页运行编号与原结果摘要需同时提供")
    if args.online and not (args.comparison and args.source_run):
        parser.error("在线模式需从本轮网页测算交接")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    base = "runtime/online-tests" if args.online and os.getenv("WORKBENCH_TEST_ENDPOINT") else "runtime/simulation"
    out = (ROOT / base / stamp).resolve()
    if not out.is_relative_to(ROOT):
        raise ValueError("输出目录不在项目内")
    out.mkdir(parents=True)
    os.chdir(out)
    sys.path[:0] = [str(ROOT), str(ROOT/"derivreport"), str(ROOT/"accounting")]
    print(f"仿真输出目录  {out}", flush=True)
    try:
        writing = bool(args.model_writing)
        model_env = dict(DEEPSEEK_API_KEY="", WORKBENCH_MAIN_CHAIN_AI="0")
        if writing:
            from simulation.online import configuration
            cfg = configuration()
            if not cfg.key:
                raise ValueError("启用模型写作需要先在项目根目录 .env 配置 DEEPSEEK_API_KEY")
            model_env = dict(DEEPSEEK_API_KEY=cfg.key, DEEPSEEK_MODEL=cfg.model,
                             DEEPSEEK_BASE_URL=cfg.endpoint, WORKBENCH_MAIN_CHAIN_AI="1")
        env = dict(DEEPSEEK_API_KEY="", OPENAI_API_KEY="", HAA_MODE="connected",
                   TYPST_BIN="python:typst", TYPST_VERSION=version("typst"), RENDER_BACKEND="typst",
                   TYPST_TEMPLATE_DIR=str(ROOT/"derivreport/typst"), TYPST_WORK_ROOT=str(out/"build"),
                   TYPST_CACHE="false", MPLCONFIGDIR=str(out/"mpl"), PYTHONUTF8="1")
        env.update(model_env)
        os.environ.update(env)
        if args.comparison:
            sys.path.extend([str(ROOT/"derivative"), str(ROOT/"riskcase/riskcase-app")])
            from simulation.comparison import run
            return run(args, edition=args.report_edition)
        from simulation.prepare import calculate, report_inputs, save, TEST, digest_file, CASE_PATH
        from simulation.report import generate
        print("[1/4] 读取湖南裕能风险包，重算合成期货盯市", flush=True)
        case, full, selected = calculate()
        save("case-v1.json",case)
        save("all-products.json",full)
        save("selected-v1.json",selected)
        print("[2/4] 校验配对，准备历史行情与采购压力情景", flush=True)
        a,b = report_inputs(case, selected, len(full["proposals"]))
        print("[3/4] 运行报告工作流、核验数值引用与仿真审核", flush=True)
        envelope, pdf = generate(case,selected,a,b, edition=args.report_edition,
                                 online=bool(args.model_writing))
        print("[4/4] 建立测试套期关系，执行有效性测试、制证与复核", flush=True)
        from simulation.ledger import account
        summary = account(case,selected,envelope)
        import json
        checks = json.loads(Path("verification-final.json").read_text(encoding="utf-8"))
        save("summary.json",dict(classification=TEST, task_id=case["task_id"], generation_id=case["generation_id"],
            input_case_sha256=digest_file(CASE_PATH), model_as_of=case["as_of"],
            history=b["market_snapshot"]["history_source"], release_override=checks["release_override"],
            chapters=checks["counts"]["chapters"], anchors=checks["anchors"], guard=checks["guard"],
            audit_package=str(pdf.parent/"audit-package.json"), verify_sheet=str(pdf.parent/"verify-sheet.pdf"),
            case_bundle=case["bundle_id"], full_bundle=full["bundle_id"], selected_bundle=selected["bundle_id"],
            candidates=len(full["proposals"]), suspended=sum(p["branch_status"]=="VALUATION_SUSPENDED" for p in full["proposals"]),
            report_bundle=envelope["bundle_id"], pdf=str(pdf), pdf_sha256=envelope["pdf_sha256"],
            report_edition=args.report_edition,
            run_mode="online" if args.model_writing else "offline",
            online_mode=bool(args.model_writing), accounting=summary))
        print(f"仿真完成。凭证已复核，储备 {summary['reserve']:,.2f} 元。有效性结论为{summary['conclusion']}。")
        print(f"共 {len(full['proposals'])} 个候选，仅核算并指定期货分支。会计包状态 {summary['status']}。")
        print(f"报告  {out / pdf}")
        print(f"凭证  {out / 'journal.json'}")
        print(f"回执  {out / 'summary.json'}")
        return 0
    except Exception as exc:
        if args.online:
            from simulation.online import OnlineError
            known = ("语义核验仍有证据不支持","反方审核发现证据冲突","在线分析与报告模型不一致",
                     "报告存在核验阻断","草稿编译或核验未通过","报告发布或核查单生成失败","报告未就绪")
            safe = isinstance(exc,OnlineError) or (isinstance(exc,ValueError) and str(exc).startswith(known))
            reason = str(exc) if safe else "在线报告未通过校验，请检查本轮核查记录"
            print("ONLINE_ERROR "+reason,flush=True)
        Path("failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
        traceback.print_exc()
        print("仿真中止。详见本轮输出目录中的 failure.txt。")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
