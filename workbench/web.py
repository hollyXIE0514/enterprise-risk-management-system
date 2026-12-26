"""Local task catalog and authenticated downstream handoffs via native service UIs."""
from contextlib import closing
from multiprocessing import get_context
from threading import Lock, Thread
import os

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pymongo import MongoClient
from orchestrator.backend.app.main import create_app
from .archive import ROOT, checked, details, files, listing, load, read, digest
from . import tasks

DIST = ROOT/"orchestrator/frontend/dist"
app=create_app()
active={}
mutex=Lock()


@app.middleware("http")
async def local(request: Request, call_next):
    host=request.headers.get("host","")
    if host!="127.0.0.1:8790" or request.headers.get("origin") not in (None, "http://"+host):
        return JSONResponse({"detail":"请从本机统一入口访问"},status_code=403)
    response=await call_next(request)
    response.headers["Cache-Control"]="no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    return response


@app.get("/desk/recent")
def recent():
    return tasks.recent()


@app.get("/desk/archive")
def archive():
    return dict(**listing(),**tasks.catalog())


@app.get("/desk/tasks/{key}")
def task_detail(key:str, version:int|None=None):
    try:
        return tasks.view(tasks.get(key,version))
    except (ValueError,KeyError,OSError,TypeError) as exc:
        raise HTTPException(409,str(exc) if isinstance(exc,ValueError) else "任务资料不完整") from exc


@app.get("/desk/tasks/{key}/draft")
def task_draft(key:str, version:int|None=None):
    try:
        t=tasks.get(key,version)
        path=checked(tasks.draft_dir(t),"draft.pdf")
        if digest(path)!=t["draft"]["hashes"]["draft.pdf"]:
            raise ValueError
        return FileResponse(path,media_type="application/pdf")
    except (ValueError,KeyError,OSError,TypeError) as exc:
        raise HTTPException(409,"未找到可核验的本轮草稿") from exc


@app.post("/desk/tasks")
def task_action(request:Request,body:dict):
    if request.headers.get("X-Workbench")!="v3":
        raise HTTPException(403)
    try:
        action=body["action"]
        if action=="create":
            t=tasks.create(body.get("settings",{}),body.get("online",False))
            key=tasks.record(t,"创建任务，提交风险识别",actor=t["actor"])
        elif action=="restore":
            key=tasks.restore(body["run"])
        else:
            if not isinstance(body.get("id"),str):
                raise ValueError("任务编号错误")
            t=tasks.decide(tasks.get(body["id"]),body)
            key=tasks.record(t,tasks.DECISIONS[action],body.get("note","").strip(),body["actor"].strip())
        return {"id":key}
    except (ValueError,KeyError,OSError,TypeError,AttributeError) as exc:
        raise HTTPException(409,str(exc) if isinstance(exc,ValueError) else "请核对提交内容或任务文件") from exc


@app.get("/desk/research")
def research():
    with MongoClient(os.environ["MONGO_URI"],serverSelectionTimeoutMS=2000) as conn:
        query=conn[os.environ["MONGO_DATABASE"]].runs.find({},{"_id":0,"task_id":1,"status":1,
            "company_name":1,"input_version":1,"run_mode":1}).sort("_id",-1).limit(100)
        return list(query)


@app.get("/desk/cases")
def cases():
    data=read(ROOT/"riskcase/riskcase-app/data/companies.json")["companies"]
    keys=("company_id","company_name","commodity","direction_code","main_business","period","source_type")
    return [{k:row.get(k) for k in keys} for row in data]


def verified(stamp):
    try:
        return details(stamp)
    except (OSError, KeyError, TypeError, ValueError) as e:
        raise HTTPException(409, f"归档核对失败，已停止交接：{e}") from e


@app.get("/desk/archive/{stamp}")
def item(stamp:str):
    return verified(stamp)


@app.get("/desk/archive/{stamp}/file/{kind}")
def artifact(stamp:str,kind:str):
    verified(stamp)
    folder,s=load(stamp)
    name=files(folder,s).get(kind)
    if not name:
        raise HTTPException(404,"本轮无此文件")
    path=checked(folder,name)
    return FileResponse(path,filename=stamp+"-"+path.name,
        content_disposition_type="inline" if path.suffix==".pdf" else "attachment")


def serve_copy(stamp,pipe):
    from server import app as native, db, mode
    from http.server import ThreadingHTTPServer
    from .ledger import prepare
    from .local_login import ledger_handler
    handler=ledger_handler(native,prepare(stamp))
    with closing(db.connect(handler.db_path)) as conn:
        mode.apply_db_setting(conn)
    with ThreadingHTTPServer(("127.0.0.1",0),handler) as http:
        def watch():
            try:
                pipe.recv()
            except EOFError:
                http.shutdown()
        Thread(target=watch,daemon=True).start()
        pipe.send(http.server_port)
        http.serve_forever()


@app.post("/desk/archive/{stamp}/ledger")
def ledger(stamp:str,request:Request):
    if request.headers.get("X-Workbench")!="open":
        raise HTTPException(403)
    if "accounting" not in verified(stamp)["files"]:
        raise HTTPException(409,"没有指定新增套期关系")
    with mutex:
        if stamp not in active or not active[stamp][0].is_alive():
            ctx=get_context("spawn")
            parent,child=ctx.Pipe()
            proc=ctx.Process(target=serve_copy,args=(stamp,child),daemon=True)
            proc.start()
            child.close()
            try:
                if not parent.poll(30):
                    raise TimeoutError
                port=parent.recv()
            except (EOFError,TimeoutError) as e:
                parent.close()
                raise HTTPException(503,"账簿副本启动失败，请查看 web.log") from e
            active[stamp]=(proc,port,parent)
        return {"port":active[stamp][1]}


@app.get("/")
@app.get("/research")
def index():
    return FileResponse(DIST/"index.html")


app.mount("/assets",StaticFiles(directory=DIST/"assets"))
