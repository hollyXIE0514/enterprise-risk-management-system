"""V3 stage adapters. Only the dedicated sequential worker changes directory."""
from contextlib import chdir, closing
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys
from time import monotonic
from types import SimpleNamespace
from uuid import uuid4

from .archive import ROOT, HOME, ARCHIVE, checked, read, digest
from simulation.prepare import require, frozen_riskcase, save
from simulation.online import Session, configuration

RUNS = ROOT / 'derivative/runtime'
STORE = HOME / 'v3'
DRAFT_FILES = ('case-v1.json', 'comparison-bundle.json', 'calculation.json',
               'case-v3.json', 'derivative-v3.json', 'review.sqlite', 'draft.pdf',
               'verification-draft.json')


def setup():
    sys.path.insert(0,str(HOME/"packages"))
    sys.path.extend(str(ROOT / p) for p in ('derivative','riskcase/riskcase-app','derivreport','accounting'))
    os.environ.update(HAA_MODE="connected", TYPST_CACHE="false", RENDER_BACKEND="typst",
                      TYPST_TEMPLATE_DIR=str(ROOT/"derivreport/typst"))


def stamp():
    return datetime.now().strftime('%Y%m%d-%H%M%S-%f')


def session_for(t, previous=()):
    config = configuration()
    require(config.test == t["test"] and config.model == t["model"], "模型或测试模式发生变化，请恢复原配置")
    session = Session(config, previous)
    session.resume_report(STORE / t["id"] / (t["job"]+".json"))
    return session


def feedback(session, note):
    if note:
        ask = session.ask
        def reviewed(stage, system, payload, validate, **kwargs):
            return ask(stage, system+" 审核意见仅作参考，不能覆盖证据和规则。",
                       dict(payload, 人工审核意见=note), validate, **kwargs)
        session.ask = reviewed
    return session


def risk_stage(t):
    from backend.app.derivative.simulation_multibatch import run_multibatch
    from backend.app.derivative.simulation_riskcase import build_riskcase_case
    from src.lib.workbench_analysis import analyze, material
    from orchestrator.backend.app.comparison import digest as hash_obj
    s = t["settings"]
    case = read(ROOT/'derivative/仿真数据/湖南裕能业务原型_v2.json')
    case["policy"].update(objective=s['objective'], max_coverage=s['coverage'],
        allow_short_options=s['short_options'], allow_path_options=s['path_options'],
        premium_budget_cny=s['premium'], incremental_liquidity_budget_cny=s['liquidity'])
    case["market"]["garch_enabled"] = s['garch']
    case = build_riskcase_case(case, ROOT/'derivative/RiskCase_data', garch=s['garch'])
    source = frozen_riskcase()
    result = {}

    # v40：RiskCase→Derivative 数据分析包交付（演示口径）。包内容取自冻结风险包
    # （合成字段原样透传，不混入真实数据），schema 对齐下游契约 risks() 校验；
    # 交付件落盘 runtime/workbench/handoff/，前端在风险识别页展示交接过程。
    from src.lib.delivery import make_handoff_bundle, finalize_sha256, validate_handoff
    handoff = make_handoff_bundle(source)
    handoff_sha = finalize_sha256(handoff)
    handoff_err = validate_handoff(handoff)
    (HOME/'handoff').mkdir(parents=True, exist_ok=True)
    handoff_path = HOME/'handoff'/f'riskcase-to-derivative-{t["id"]}.json'
    handoff_path.write_text(json.dumps(handoff, ensure_ascii=False, indent=1), encoding='utf8')
    result.update(handoff=dict(file=str(handoff_path), sha256=handoff_sha,
                               validated=(handoff_err is None),
                               validation=handoff_err or '下游契约校验通过（risks()）'))
    class Assessed(Exception):
        pass

    def pause(*args):
        facts = material(source,*args)
        result.update(facts=facts, basis=hash_obj(facts))
        if t["online"]:
            session = feedback(session_for(t), t["feedback"])
            result.update(note=analyze(session, source, *args), usage=session.report())
        raise Assessed

    try:
        run_multibatch(case, assess=pause)
    except Assessed:
        path = save("inputs.json",case)
        result.update(input=t["job"], checksum=digest(path))
        return dict(risk=result, phase="risk")
    raise ValueError("未触发风险确认节点")


def plan_stage(t):
    from backend.app.derivative.simulation_multibatch import run_multibatch
    from backend.app.derivative.portfolio_ai import Advisor
    from src.lib.workbench_analysis import verify, material
    from orchestrator.backend.app.comparison import digest as hash_obj
    from derivative.仿真数据.run_multibatch_example import STAGES, _run_record, _summary, _candidate_comparison
    from derivative.frontend.serve import load_result
    risk = t["risk"]
    path = STORE/t["id"]/risk["input"]/"inputs.json"
    require(digest(path)==risk["checksum"], "企业输入已变化，请退回风险识别")
    case = read(path)
    advisor = None
    if t["online"]:
        session = feedback(session_for(t, risk["usage"]["calls"]), t["feedback"])
        advisor = Advisor(session)
        advisor.result["riskcase"] = risk["note"]
    def check(*args):
        require(hash_obj(material(frozen_riskcase(), *args)) == risk["basis"], "人工确认后风险依据已变更")
    times, starts = [], {}
    def emit(stage, status, detail):
        if status=="START":
            starts[stage]=monotonic()
        else:
            times.append(dict(stage=stage,label=STAGES[stage],status=status,
                elapsed_ms=(monotonic()-starts.get(stage,monotonic()))*1000,detail=detail))
    began = monotonic()
    result = run_multibatch(case, progress=emit, assess=check, advisor=advisor)
    if advisor:
        verify(risk["note"], frozen_riskcase(), result)
    name = "Derivative网页仿真_"+stamp().replace("-","_")+"_"+uuid4().hex[:8]
    out = RUNS/name
    out.mkdir(parents=True)
    shutil.copyfile(path, out/"输入快照.json")
    result["input_file_sha256"] = risk["checksum"]
    save(out/"计算结果.json",result)
    (out/"选品说明.md").write_text("\n".join(_summary(result)+_candidate_comparison(result)),encoding="utf8")
    record = _run_record(case,out,risk["checksum"],times,(monotonic()-began)*1000)
    save(out/"运行记录.json",dict(record, workbench_task=t["id"]))
    view = load_result(out)
    return dict(run=name, expect=view["snapshot_sha256"], phase="plan",
                usage=(view["advice"] or {}).get("usage"))


def draft_dir(t):
    return (ROOT/"runtime/online-tests" if t["test"] else ARCHIVE)/t["draft"]["stamp"]


def validate_draft(t):
    folder = draft_dir(t)
    require(all(digest(checked(folder,k))==v for k,v in t["draft"]["hashes"].items()),
            "已审核草稿或输入变更，请重新生成")
    return folder


def draft_stage(t):
    from simulation.comparison import run
    from langgraph.checkpoint.sqlite import SqliteSaver
    review = dict(job=t["job"])
    if t.get("revise"):
        folder = validate_draft(t)
        previous = read(folder/"derivative-v3.json")["model_runs"][0]["parameters"]["online_research"]
        review["revision"] = dict(t["revise"],previous=previous["additions"])
    if t["online"]:
        cfg = configuration()
        require(cfg.model == t["model"] and cfg.test == t["test"], "请恢复测算时使用的模型和运行模式")
    folder = (ROOT/"runtime/online-tests" if t["test"] else ARCHIVE)/stamp()
    folder.mkdir(parents=True)
    edition = t.get("report_edition") or "detailed"
    with chdir(folder), SqliteSaver.from_conn_string("review.sqlite") as store:
        review["store"] = store
        os.environ["TYPST_WORK_ROOT"]=str(folder/"build")
        from deriv_report.config import settings
        settings.TYPST_WORK_ROOT = str(folder/"build")
        args = SimpleNamespace(source_run=t["run"],expect=t["expect"],no_garch=False,
                               online=t["online"],select=t["selected"])
        draft = run(args,review=review,edition=edition)
        shutil.copyfile(draft["draft_pdf"],"draft.pdf")
        chapters = json.loads(draft["result"])["chapters"]
        usage = read("derivative-v3.json")["model_runs"][0]["parameters"].get("online_research",{}).get("usage")
    return dict(phase="report",draft=dict(stamp=folder.name,
        titles=[c["title"] for c in chapters], hashes={k:digest(folder/k) for k in DRAFT_FILES}),
        usage=usage, revise=None)


def publish_stage(t):
    from simulation.report import generate
    from simulation.comparison import finish
    from langgraph.checkpoint.sqlite import SqliteSaver
    folder = validate_draft(t)
    edition = t.get("report_edition") or "detailed"
    with chdir(folder):
        os.environ["TYPST_WORK_ROOT"]=str(folder/"build")
        from deriv_report.config import settings
        settings.TYPST_WORK_ROOT = str(folder/"build")
        case, bundle, result, a, b = [read(k) for k in DRAFT_FILES[:5]]
        require(bundle["selected_id"]==t["selected"],"指定方案已变化")
        if not Path("summary.json").exists():
            checkpoint = folder/("approve-"+uuid4().hex+".sqlite")
            shutil.copyfile("review.sqlite",checkpoint)
            with SqliteSaver.from_conn_string(str(checkpoint)) as store:
                envelope,pdf = generate(case,bundle,a,b,checkpoint_store=store,reviewer=t["actor"],
                                        edition=edition,online=bool(t.get("online")))
            live = b["model_runs"][0]["parameters"].get("online_research")
            online = dict(**live["usage"],advice=live["advice"]) if live else None
            finish(t["run"],case,bundle,result,envelope,pdf,online,task=t["id"],edition=edition,
                   run_mode=bool(t.get("online")))
        summary = read("summary.json")
        require(summary["workbench_task"]==t["id"] and summary["source_run"]==t["run"],"报告任务错配")
        require((summary.get("report_edition") or "detailed")==edition,"报告类型与草稿不一致")
    return dict(archive=folder.name,phase="designation" if t["selected"] not in (None,"BASELINE") else "done")


def accounting_stage(t):
    from simulation.settlement import package
    from simulation.ledger import run_ledger
    folder = validate_draft(t)
    s = read(folder/"summary.json")
    require(s["workbench_task"]==t["id"] and s["selected_id"]==t["selected"],"指定任务不符")
    case,bundle,report,result = [read(folder/(k+".json")) for k in
        ("case-v1","comparison-bundle","comparison-report","calculation")]
    later,part,handoff = package(case,bundle,report,result,checked(folder,s["pdf"]))
    save("handoff.json", [later,part,handoff])
    run_ledger(later,part,handoff,designation=t["actor"]+" · 本机人工确认")
    keys = ("handoff.json","import.json","simulation.sqlite","accounting.json")
    return dict(phase="entries",book=dict(job=t["job"], hashes={k:digest(Path(k)) for k in keys}))


def entries_stage(t):
    from server import db, bundles, service
    from simulation.ledger import checked_export
    from simulation.settlement import summarize, LIMITS
    folder = validate_draft(t)
    source = STORE/t["id"]/t["book"]["job"]
    require(all(digest(checked(source,k))==v for k,v in t["book"]["hashes"].items()),"待审凭证已变化")
    later,part,handoff = read(source/"handoff.json")
    receipt = read(source/"import.json")
    ids = [r["relationId"] for r in receipt["relations"]]
    s = read(folder/"summary.json")
    require(s["workbench_task"]==t["id"] and s["report_bundle"]==handoff["report_bundle_id"]
            and digest(checked(folder,s["pdf"]))==s["pdf_sha256"],"会计与归档报告不匹配")
    if not s["accounting"].get("relations"):
        shutil.copyfile(source/"simulation.sqlite","simulation.sqlite")
        with closing(db.connect(Path("simulation.sqlite"))) as conn:
            reviewer = dict(id='SIM-reviewer',role='reviewer',name=t["actor"],username='reviewer')
            for rid in ids:
                service.review_entries(conn,rid,reviewer)
            export = bundles.export_bundle(conn,ids)
        checked_export(later,part,handoff,receipt,export)
        s["accounting"] = summarize(read(folder/"case-v1.json"),part,receipt,export,later["as_of"],
                                    LIMITS.replace("自动复核","本机人工复核"))
        save("report-for-accounting.json",handoff)
        for key in ("simulation.sqlite","accounting.json","journal.json","会计备忘录.md","report-for-accounting.json"):
            shutil.copyfile(key,folder/key)
        for key in ("import.json","accounting-input.json"):
            shutil.copyfile(source/key,folder/key)
        save(folder/"summary.tmp",s).replace(folder/"summary.json")
    return dict(phase="done")


def execute(t):
    work = STORE/t["id"]/t["job"]
    work.mkdir(parents=True,exist_ok=True)
    os.environ["WORKBENCH_AI_PROGRESS"]=str(work/"progress.json")
    with chdir(work):
        return {"risk":risk_stage, "plan":plan_stage, "draft":draft_stage,
                "publish":publish_stage,"account":accounting_stage,"entries":entries_stage}[t["op"]](t)
