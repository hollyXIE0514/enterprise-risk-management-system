"""V3 local simulation. Mongo owns the active revision; files are immutable stage snapshots."""
from datetime import datetime
from functools import lru_cache
import os
import re
from uuid import uuid4
import traceback

from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError
from redis import Redis
from redis.exceptions import RedisError

from derivative.frontend.serve import load_result, run_flags
from simulation.online import configuration, OnlineError
from simulation.prepare import require, save
from .archive import checked, digest, read
from .stages import STORE, RUNS, draft_dir, execute, setup

STREAM="workbench:v3:jobs"
RUN=re.compile(r"Derivative网页仿真_(\d{8})_(\d{6})_(\d{6})_([a-f0-9]{8})")
DEFAULTS=dict(objective="compare",premium=350000,liquidity=850000,coverage=1,
              short_options=True,path_options=True,garch=True)
ACTIONS={
    "risk":{"approve":"plan","returnRisk":"risk"},
    "plan":{"compare":"draft","select":"draft","returnRisk":"risk","redesign":"plan"},
    "report":{"approve":"publish","rewrite":"draft","edit":"draft","returnPlan":None,"returnRisk":"risk"},
    "designation":{"approve":"account","skip":None,"returnPlan":None},
    "entries":{"approve":"entries","returnBook":None,"returnPlan":None},
}
LABELS=dict(risk="风险识别",plan="方案测算",draft="报告草稿",publish="报告归档",
            account="会计处理",entries="凭证复核")
DECISIONS=dict(approve="审核通过",compare="通过方案比较，不指定",select="确认指定方案",returnRisk="退回风险识别",
               redesign="退回重新设计",rewrite="退回重写",edit="人工修订",returnPlan="退回方案选择",
               skip="暂不演练会计",returnBook="退回套期关系",retry="重试",cancel="撤回失败操作")


@lru_cache
def collection():
    return MongoClient(os.environ["MONGO_URI"],serverSelectionTimeoutMS=3000)[os.environ["MONGO_DATABASE"]].workbench_v3


@lru_cache
def queue():
    return Redis.from_url(os.environ["REDIS_URL"],socket_timeout=5)


def now():
    return datetime.now().isoformat(timespec="seconds")


def settings(raw):
    s={**DEFAULTS,**raw}
    run_flags(s)
    require(s["coverage"]>0, "保护比例须大于零")
    return s


def create(raw, online):
    require(type(online) is bool,"运行模式错误")
    cfg=configuration()
    require(not online or cfg.key,"请先配置模型密钥")
    key="V3-"+datetime.now().strftime("%Y%m%d-%H%M%S-")+uuid4().hex[:8]
    return dict(_id=key,id=key,schema=3,created=now(),rev=0,events=[],phase="start",
                online=online,model=cfg.model if online else "离线",test=online and cfg.test,
                settings=settings(raw),actor="本机操作员",op="risk",feedback="",job=uuid4().hex,
                status="queued",error="",selected=None,report_edition="detailed")


def snapshot(t):
    return {k:v for k,v in t.items() if k not in ("events","before","_id")}


def record(t,label,note="",actor="系统"):
    prev=t["rev"]
    t["rev"]+=1
    t["updated"]=now()
    event=dict(time=t["updated"],label=label,note=note,actor=actor,rev=t["rev"],phase=t["phase"])
    if t["status"]=="waiting":
        folder=STORE/t["id"]
        folder.mkdir(parents=True,exist_ok=True)
        path=save(folder/(uuid4().hex+".json"),snapshot(t))
        event.update(file=path.name,checksum=digest(path))
    t["events"]=[*t["events"],event]
    if prev:
        res=collection().replace_one({"_id":t["id"],"rev":prev},t)
        require(res.matched_count==1,"任务状态已更新，请刷新后再处理")
    else:
        try:
            collection().insert_one(t)
        except DuplicateKeyError:
            if not t.get("legacy"):
                raise
    if t["status"]=="queued":
        try:
            queue().xadd(STREAM,{"task":t["id"]},maxlen=512)
        except RedisError:
            # Mongo remains authoritative; the worker also reconciles missed notifications.
            pass
    return t["id"]


def get(key,version=None):
    require(isinstance(key,str) and bool(re.fullmatch(r"V3-[0-9a-f-]{20,48}",key)), "无效任务编号")
    t=collection().find_one({"_id":key})
    require(t is not None,"任务不存在")
    if version is not None:
        event=next((e for e in t["events"] if e["rev"]==version and e.get("file")),None)
        require(event,"该步骤没有可读快照")
        path=checked(STORE/key,event["file"])
        require(digest(path)==event["checksum"],"版本快照已变化")
        t=dict(read(path),events=t["events"],readonly=True)
    return t


def result(t):
    name=t["run"]
    require(RUN.fullmatch(name) and (RUNS/name).resolve().parent==RUNS.resolve(),"测算编号错误")
    folder=RUNS/name
    data=load_result(folder)
    require(data["snapshot_sha256"]==t["expect"] and digest(checked(folder,"输入快照.json"))==
            read(checked(folder,"计算结果.json"))["input_file_sha256"],"历史输入或测算结果已变化")
    return data


def legacy_list():
    for path in sorted(RUNS.glob("Derivative网页仿真_*/运行记录.json"),reverse=True):
        m=RUN.fullmatch(path.parent.name)
        if not m or path.parent.resolve().parent!=RUNS.resolve():
            continue
        try:
            row=read(path)
            if row.get("workbench_task") or row["run_id"]!=path.parent.name:
                continue
            progress=path.parent.with_suffix(".progress.json")
            info=read(progress) if progress.exists() else {}
            if info.get("test"):
                continue
            yield dict(run=path.parent.name,stamp="-".join(m.groups()[:3]),model=info.get("model","离线"))
        except (OSError,ValueError,KeyError,TypeError):
            continue


def restore(name):
    require(any(r["run"]==name for r in legacy_list()),"没有可恢复的正式测算")
    key="V3-"+name.split("_",1)[1].replace("_","-")
    if collection().find_one({"_id":key}):
        return key
    data=load_result(RUNS/name)
    a=data["advice"] or {}
    usage=a.get("usage",{})
    require(not usage.get("test"),"测试任务不能导入")
    r=data["rules"]
    t=create(dict(objective=r["objective"],premium=r["premium_budget_cny"],liquidity=r["incremental_liquidity_budget_cny"],
                  coverage=r["max_coverage"],short_options=r["allow_short_options"],path_options=r["allow_path_options"],
                  garch=data["model"]["status"]!="DISABLED"),False)
    t.update(_id=key,id=key,run=name,expect=data["snapshot_sha256"],online=bool(a),model=usage.get("model","离线"),
             status="waiting",phase="plan",usage=usage,op=None,legacy=True,
             risk=dict(note=a.get("riskcase"),facts=dict(windows=[dict(date=d,net=n,direction="销售防跌" if n>0 else "采购防涨")
                    for d,n in data["exposure"].items()])))
    result(t)
    return record(t,"恢复 V2 测算","沿用既有结果，未补记人工审批")


def recent():
    fields = ("id", "updated", "model", "online", "phase", "status", "op", "rev")
    return list(collection().find({"test": {"$ne": True}},
                                  {"_id": 0, **dict.fromkeys(fields, 1)}).sort("updated", -1).limit(3))


def catalog():
    rows=list(collection().find({},{"_id":0,**dict.fromkeys(
        ("id","created","updated","model","online","test","phase","status","op","run","archive","rev","report_edition"),1)}).sort("updated",-1))
    imported={r.get("run") for r in rows}
    return dict(tasks=rows,legacy=[r for r in legacy_list() if r["run"] not in imported])


def view(t):
    data=snapshot(t)
    data.setdefault("report_edition","detailed")
    data["events"]=[dict(time=e["time"],label=e["label"],note=e["note"],actor=e["actor"],rev=e["rev"],
                         phase=e["phase"],available="file" in e) for e in t["events"]]
    if t.get("run"):
        data["result"]=result(t)
        data["sources"]=[dict(file=row["file"].replace(chr(92),"/").split("/")[-1],sha256=row["sha256"])
                         for row in read((RUNS/t["run"])/"运行记录.json").get("source_workbooks",[])]
        if not data["risk"].get("checksum"):
            data["risk"]=dict(data["risk"],checksum=digest((RUNS/t["run"])/"输入快照.json"))
    if t.get("draft") and t["online"]:
        folder=draft_dir(t)
        key="derivative-v3.json"
        require(digest(checked(folder,key))==t["draft"]["hashes"][key],"草稿依据变化")
        additions=read(folder/key)["model_runs"][0]["parameters"]["online_research"]["additions"]
        data["paragraphs"]={f"{sid}:{i}":p["text"] for sid,rows in additions.items() for i,p in enumerate(rows)}
    if t.get("book"):
        f=checked(STORE/t["id"]/t["book"]["job"],"accounting.json")
        require(digest(f)==t["book"]["hashes"]["accounting.json"],"凭证内容变化")
        data["relations"]=read(f)["relations"]
    if t["status"] in ("running","failed"):
        path=STORE/t["id"]/t["job"]/"progress.json"
        if path.exists():
            data["progress"]=read(path)
    return data


def decide(t,body):
    require(t["rev"]==body.get("rev") and not t.get("readonly"),"版本已变化，请刷新")
    action=body["action"]
    actor=body.get("actor","").strip()
    note=body.get("note","").strip()
    require(0<len(actor)<=24 and len(note)<=600,"请填写复核人，意见限 600 字")
    require(not re.search(r"[<>\r\n]",actor),"请填写有效的复核人姓名")
    phase=t["phase"]
    if t["status"]=="failed":
        require(action in ("retry","cancel"),"请重试或撤回失败操作")
        if action=="cancel":
            require(t.get("before"),"初次识别失败，请重试或新建任务")
            return dict(t["before"],_id=t["id"],events=t["events"],rev=t["rev"])
        t.update(status="queued",error="")
        return t
    require(t["status"]=="waiting" and action in ACTIONS.get(phase,{}),"当前阶段不接受该操作")
    if action in ("returnPlan","returnRisk","returnBook","redesign","rewrite","edit"):
        require(note,"请填写退回或修改原因")
    op=ACTIONS[phase][action]
    t.update(before=snapshot(t),actor=actor,feedback=note if action in ("returnRisk","redesign","approve") else "",
             op=op,job=uuid4().hex,status="queued" if op else "waiting",error="")
    if action in ("returnRisk","returnPlan","redesign"):
        for k in ("draft","archive","book","revise","selected"):
            t.pop(k,None)
        if action=="returnPlan":
            t["phase"]="plan"
            t["usage"]=(result(t)["advice"] or {}).get("usage")
        else:
            for k in ("run","expect","usage"):
                t.pop(k,None)
            if action=="returnRisk" or t.get("legacy"):
                t.update(settings=settings(body.get("settings",t["settings"])),op="risk",legacy=False)
                t.pop("risk",None)
            else:
                require(body.get("settings",t["settings"])==t["settings"],"预算变更需要重新核对风险")
    if action in ("compare","select"):
        selected=body.get("selected") if action=="select" else None
        require(action=="compare" or selected in [o["id"] for o in result(t)["options"]],"请选择本轮方案")
        edition=body.get("report_edition")
        if edition is not None:
            try:
                from deriv_report.report_spec import REPORT_EDITIONS
            except ImportError:
                REPORT_EDITIONS=("detailed","lite")
            require(edition in REPORT_EDITIONS,"报告类型仅支持详细版或精炼版")
            t["report_edition"]=edition
        else:
            t.setdefault("report_edition","detailed")
        t["selected"]=selected
    if action in ("rewrite","edit"):
        require(t["online"],"离线报告请退回调整条件，或归档后编辑工作副本")
        targets=body.get("targets",[])
        edits=body.get("edits",{})
        chapters=8 if t.get("report_edition")=="lite" else 12
        require(isinstance(targets,list) and all(c in [f"S{i:02}" for i in range(1,chapters+1)] for c in targets),"章节无效")
        require(isinstance(edits,dict) and all(k in view(t)["paragraphs"] and isinstance(v,str) and 60<=len(v)<=360
                for k,v in edits.items()),"只允许修改本轮研究段，每段 60 至 360 字")
        require((action=="rewrite" and targets and not edits) or (action=="edit" and len(edits)==1 and not targets),
                "请指定重写章节或一段修订内容")
        t["revise"]=dict(targets=targets,edits=edits,note=note)
    if action=="returnBook":
        t.pop("book",None)
        t["phase"]="designation"
    if action=="skip":
        t["phase"]="done"
    return t


def process(t):
    try:
        t.update(execute(t),status="waiting",error="")
        t.pop("before",None)
        label=LABELS[t["op"]]+"完成"
    except Exception as exc:
        traceback.print_exc()
        t.update(status="failed",error=str(exc)[:350] if isinstance(exc,(ValueError,OnlineError)) else
                 "处理失败，请查看 runtime/workbench/logs/v3.log")
        label=LABELS[t["op"]]+"未完成"
    record(t,label,t.get("error",""))


def worker():
    setup()
    db=collection()
    # One worker per local workbench. Never retry an interrupted paid request silently.
    for t in db.find({"status":"running"}):
        t.update(status="failed",error="上次执行中断，请核对调用记录后重试")
        record(t,"中断待恢复")
    while True:
        t=db.find_one_and_update({"status":"queued"},{"$set":{"status":"running"}},
                                 sort=[("updated",1)],return_document=ReturnDocument.AFTER)
        if t:
            process(t)
        else:
            queue().xread({STREAM:"$"},block=1200,count=1)


if __name__=="__main__":
    worker()
