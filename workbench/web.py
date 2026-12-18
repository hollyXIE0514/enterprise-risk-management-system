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
from .archive import ROOT, checked, details, files, listing, load, read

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


@app.get("/desk/archive")
def archive():
    return listing()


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
        raise HTTPException(409,"归档核对失败，已停止交接") from e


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
