"""Local comparison pipeline. Explicit selection is required for a test ledger."""
import json
from datetime import date
from pathlib import Path
import re

from .prepare import ROOT, HISTORY, TEST, digest_file, history, read, require, save, frozen_riskcase
from .report import generate

DERIV = ROOT / "derivative"


def calculate(args):
    from backend.app.derivative.simulation_riskcase import build_riskcase_case
    from backend.app.derivative.simulation_multibatch import run_multibatch
    from orchestrator.backend.app.comparison import digest, risks
    source = frozen_riskcase()
    context = risks(source)
    template = json.loads(read(DERIV/"仿真数据/湖南裕能业务原型_v2.json"))
    expected = None
    garch = not args.no_garch
    if args.source_run:
        require(re.fullmatch(r"Derivative网页仿真_\d{8}_\d{6}_\d{6}_[a-f0-9]{8}", args.source_run)
                and not args.no_garch, "需使用原始网页运行编号和模型配置")
        folder = (DERIV/"runtime"/args.source_run).resolve()
        require(folder.parent == (DERIV/"runtime").resolve() and folder.is_relative_to(ROOT), "无效网页目录")
        result_path = folder/"计算结果.json"
        require(digest_file(result_path) == args.expect, "网页结果已变化，请重新分析")
        expected = json.loads(read(result_path))
        saved = expected["inputs"]
        require(digest_file(folder/"输入快照.json") == expected["input_file_sha256"] and
                json.loads(read(folder/"输入快照.json")) == saved, "输入快照已变化")
        garch = saved["observed_market"]["calibration"]["status"] != "DISABLED"
        for k in ("premium_budget_cny","incremental_liquidity_budget_cny","max_coverage","objective",
                  "allow_short_options","allow_path_options"):
            template["policy"][k] = saved["policy"][k]
    else:
        template["policy"].update(objective="compare", max_coverage=1.0, allow_short_options=True,
                                  allow_path_options=True)
    inputs = build_riskcase_case(template, DERIV/"RiskCase_data", garch=garch)
    if expected:
        require(digest(inputs) == digest(saved), "本地行情或业务底稿已变化")
    inputs["riskcase_context"] = context
    advice = (expected or {}).get("advice")
    require(bool(advice)==bool(getattr(args,"online",False)), "网页模式与复算模式不匹配")
    from backend.app.derivative.portfolio_ai import replay, checked_review, checked_design, FrozenAdvisor, DYNAMIC_VERSIONS, SUPPORTED
    modern = advice and advice.get("version") in SUPPORTED
    if advice and "version" in advice and not modern:
        raise ValueError("不支持的推荐版本")
    result = run_multibatch(inputs,advisor=FrozenAdvisor(advice) if modern else None,
                            dynamic=not expected or "dynamic_assessment" in expected or (advice or {}).get("version") in DYNAMIC_VERSIONS,
                            propose=replay(advice) if advice and not modern else None)
    if advice:
        if modern:
            advice = result["advice"]
        if "riskcase" in advice:
            from src.lib.workbench_analysis import verify
            verify(advice["riskcase"], source, result)
            positions = result["profiles"]["BASE"]["candidates"][advice["candidate"]]["legs"]
            advice = {**advice, **checked_design(advice["riskcase"], positions)}
        # Never carry free-form comparisons into the signed report, including pre-upgrade runs.
        review = checked_review(result["profiles"]["BASE"],advice["candidate"],advice.get("checks",()))
        result["advice"] = dict(advice,review=review)
    if expected:
        names = ["profiles","protocol_hash","market_model","path_hashes","quotes","stress_paths"]
        if "dynamic_hash" in expected or "dynamic_assessment" in expected or "dynamic_assessment" in result:
            from backend.app.derivative.simulation_multibatch import _digest
            data = expected.get("dynamic_assessment")
            require(isinstance(data,dict) and data.get("input_hash")==_digest(saved)
                    and expected.get("dynamic_hash")==_digest(data)
                    and result.get("dynamic_assessment")==dict(data,input_hash=result["input_hash"]),
                    "网页分期敏感性复算不一致")
        if "pricing_hash" in expected or "pricing_assessment" in expected:
            # The report bridge adds riskcase_context after verifying the original
            # web snapshot. Validate both bindings, then compare all pricing evidence.
            from backend.app.derivative.simulation_multibatch import _digest
            original_hash = _digest(saved)
            require(expected.get("input_hash") == original_hash and
                    expected.get("pricing_hash") == _digest(expected.get("pricing_assessment")),
                    "网页定价复核摘要无效")
            for name in ("pricing_assessment", "pricing_routes"):
                source_record = expected.get(name)
                require(isinstance(source_record,dict) and source_record.get("input_hash") == original_hash
                        and result[name] == {**source_record, "input_hash":result["input_hash"]},
                        "网页定价复核与报告不符 "+name)
        for name in names:
            require(name in expected, "网页结果缺少字段 "+name)
            require(digest(result[name]) == digest(expected[name]), "网页结果复算不一致 "+name)
    return source, result


def run(args, *, review=None, edition="detailed"):
    from deriv_report.report_spec import REPORT_EDITION_LITE, normalize_edition
    from orchestrator.backend.app.comparison import assemble, report_view, digest
    edition = normalize_edition(edition)
    print("[1/4] 核对 RiskCase 来源与企业资料，重算分期净敞口和所有候选", flush=True)
    source, result = calculate(args)
    save("calculation.json", result)
    print("[2/4] 基座核验代次、预算、方向和指定范围", flush=True)
    case, bundle = assemble(source, result, args.select)
    save("case-v1.json", case)
    save("comparison-bundle.json", bundle)
    points = history(date.fromisoformat(case["as_of"]))
    metadata = dict(path=HISTORY.relative_to(ROOT).as_posix(), sha256=digest_file(HISTORY),
                    first=points[0][0], last=points[-1][0], role="historical_context_only")
    a,b = report_view(case, bundle, result, points, metadata)
    print("[3/4] DerivReport 多方案报告、引用核查与本地仿真复核", flush=True)
    online = None
    if "advice" in result:
        from .online import Session
        if edition == REPORT_EDITION_LITE:
            from deriv_report.claims.lite_live import prepare
        else:
            from deriv_report.claims.live import prepare
        advice = result["advice"]
        previous = advice["usage"]
        session = Session(previous=previous["calls"])
        from src.lib.workbench_analysis import STAGES
        stages = list(STAGES) if "riskcase" in advice else []
        if "trace" in advice:
            stages.extend(entry["stage"] for entry in advice["trace"])
        else:
            stages.extend(["Derivative · 方案设计约束" if "riskcase" in advice else "Derivative · 需求分析",
                           "Derivative · 候选组合设计","Derivative · 方案复核"])
        require(session.config.model==previous["model"] and session.config.test==previous["test"]
                and [c["stage"] for c in session.calls if c["ok"]]==stages, "在线分析与报告模型不一致，请重新运行")
        identity = [args.source_run,args.expect,bundle["content_hash"],session.config.model,session.config.test]
        if review:
            identity.append(review["job"])
        publication = digest(identity)
        session.resume_report(DERIV/"runtime"/args.source_run/("pending-"+publication+".json"))
        # Keep unverified free text in the calculation audit only.
        if advice.get("explanation_source")=="VERIFIED_METRICS":
            advice = {k:v for k,v in advice.items() if k!="trace"}
        live = prepare(session,a,b,advice, revision=review and review.get("revision"))
        b["model_runs"][0]["parameters"]["online_research"] = live
        online = dict(**live["usage"],advice={k:v for k,v in advice.items() if k!="usage"})
    run_mode_online = bool(getattr(args, "online", False) or getattr(args, "model_writing", False))
    if review:
        return generate(case, bundle, a, b, checkpoint_store=review["store"], edition=edition,
                        online=run_mode_online)
    envelope, pdf = generate(case,bundle,a,b, edition=edition, online=run_mode_online)
    finish(args.source_run, case, bundle, result, envelope, pdf, online, edition=edition,
           run_mode=run_mode_online)
    if online:
        session.save_pending(finished=True)
    return 0


def finish(source_run, case, bundle, result, envelope, pdf, online, *, task=None, edition="detailed",
           run_mode=False):
    from orchestrator.backend.app.comparison import digest
    envelope.update(selected_id=bundle["selected_id"], comparison_hash=bundle["content_hash"])
    save("comparison-report.json", envelope)
    print("[4/4] 校验指定范围，按需执行独立的期后会计回放", flush=True)
    checks = json.loads(read("verification-final.json"))
    if online:
        require(checks["debate"]["summary"]["engine"]=="llm" and checks["semantic"]["engine"]=="llm"
                and checks["online_usage"]=={k:v for k,v in online.items() if k!="advice"},"在线核查未完成")
    selected = bundle["selected_id"]
    ledger = dict(status="NOT_SELECTED" if selected is None else "NO_NEW_HEDGE")
    if selected not in (None, "BASELINE"):
        ledger = dict(status="PENDING_DESIGNATION")
    if selected not in (None, "BASELINE") and not task:
        from .settlement import settle
        require(digest(json.loads(read("calculation.json"))) == digest(result), "计算结果已更改")
        ledger = settle(case, bundle, envelope, result, pdf)
    summary = dict(classification=TEST, task_id=case["task_id"], generation_id=case["generation_id"],
        input_hash=case["input_hash"], source_run=source_run, riskcase=case["riskcase_context"],
        model_as_of=case["as_of"], model_status=bundle["model_status"], comparison_id=bundle["bundle_id"],
        report_bundle=envelope["bundle_id"], candidates=bundle["candidate_count"], eligible=bundle["eligible_count"],
        comparison_ids=[r["id"] for r in bundle["comparisons"]], selected_id=selected, focus_id=bundle["focus_id"],
        pdf=str(pdf), pdf_sha256=envelope["pdf_sha256"], chapters=checks["counts"]["chapters"],
        anchors=checks["anchors"], guard=checks["guard"], release_override=checks["release_override"],
        verify_sheet=str(pdf.parent/"verify-sheet.pdf"), audit_package=str(pdf.parent/"audit-package.json"),
        accounting=ledger, report_edition=edition,
        run_mode="online" if (run_mode or online) else "offline",
        online_mode=bool(run_mode or online))
    if online:
        summary["online"] = online
    if task:
        summary["workbench_task"] = task
        save("summary.tmp", summary).replace("summary.json")
    else:
        save("summary.json", summary)
    print(f"当前指定 {selected or '无'}，仿真会计 {ledger['status']}")
    print(f"报告  {pdf.resolve()}")
    print(f"回执  {Path('summary.json').resolve()}")
    return 0
