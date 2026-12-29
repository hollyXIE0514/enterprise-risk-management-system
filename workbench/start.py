"""Single-machine workbench. Service state is isolated from development and production."""
from contextlib import ExitStack
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
from importlib.metadata import version

from .archive import HOME, ROOT

URL = "http://127.0.0.1:8790/"


def local_get(port, path):
    # Direct loopback requests only. Never follow redirects or use a system proxy.
    connection = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        if response.status != 200:
            return ""
        return response.read(4096).decode("utf8", errors="ignore")
    except (OSError, HTTPException):
        return ""
    finally:
        connection.close()


def ready():
    try:
        health = json.loads(local_get(8790, "/api/v1/health/ready"))
    except ValueError:
        return False
    return (isinstance(health, dict) and health.get("status") == "ready"
            and "DerivReport 审核台" in local_get(8791, "/static/index.html")
            and "套期会计智能体" in local_get(8792, "/")
            and "Derivative Agent" in local_get(8793, "/"))


def show_workbench(open_browser):
    print("企业智能风险管理系统", URL, " ·  仅本机仿真")
    if open_browser:
        try:
            import webbrowser
            if webbrowser.open(URL, new=2):
                return
        except (OSError, webbrowser.Error):
            pass
        print("未能自动打开浏览器，请手动访问", URL)
        if sys.stdin.isatty():
            input("按回车继续…")


def wait_for(test, label, timeout=90):
    until = time.monotonic()+timeout
    while time.monotonic() < until:
        try:
            if test():
                return
        except Exception:
            pass
        time.sleep(.3)
    raise RuntimeError(f"{label} 未就绪，请检查 {HOME}/logs")


def launch(open_browser=False):
    from pymongo import MongoClient
    from redis import Redis

    def stop(p):
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=6)
            except subprocess.TimeoutExpired:
                p.kill()

    def start(name, args, cwd=ROOT, **extra):
        log = resources.enter_context((HOME/"logs"/(name+".log")).open("ab"))
        proc = subprocess.Popen(args, cwd=cwd, env={**os.environ, **extra}, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT)
        resources.callback(stop, proc)
        processes[name] = proc

    def module(name, target, *args, **extra):
        start(name,[sys.executable,"-B","-X","utf8","-u","-m",target,*args],**extra)

    def free(port):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",port))

    def listening(port):
        with socket.create_connection(("127.0.0.1",port),timeout=.4):
            return True

    def port_up(port):
        try:
            return listening(port)
        except OSError:
            return False

    for port in (8790,8791,8792,8793,27967,16387):
        try:
            free(port)
        except OSError as e:
            if port == 8790 and "<title>企业智能风险管理系统</title>" in local_get(port, "/"):
                print("检测到工作台已在运行，正在确认各模块状态…")
                wait_for(ready, "已有工作台的基座、报告、会计或测算服务", timeout=20)
                print("正在使用已有工作台，无需重复启动。")
                show_workbench(open_browser)
                return
            raise RuntimeError(
                f"本机端口 {port} 不可用。若工作台正在启动，请稍候再试。"
                f"若持续出现，请在终端运行 netstat -ano | findstr :{port} 查看占用情况。"
            ) from e
    for sub in ("logs","mongo","redis","reports","accounting","mpl"):
        (HOME/sub).mkdir(parents=True,exist_ok=True)
    mongod = shutil.which("mongod") or next(iter(sorted(Path("C:/Program Files/MongoDB/Server").glob("*/bin/mongod.exe"),reverse=True)),None)
    redis = shutil.which("redis-server")
    if not (mongod and redis):
        raise RuntimeError("请安装 MongoDB 和 Redis，详见 workbench/README.md")
    if not (HOME/"report-static/editor.html").is_file():
        raise RuntimeError("请运行 run_workbench.cmd --prepare 构建报告前端")
    if not (ROOT/"orchestrator/frontend/dist/index.html").is_file():
        raise RuntimeError("请先在 orchestrator/frontend 构建工作台")
    # The report service uses its own working tree for datasets, drafts and versions.
    for sub in ("bundles","reverse"):
        src = ROOT/"derivreport/data"/sub
        target = HOME/"reports/data"/sub
        if src.is_dir() and not target.exists():
            shutil.copytree(src,target)
    secret = HOME/"local-access.txt"
    if not secret.exists():
        secret.write_text(secrets.token_urlsafe(14),encoding="utf8")
    mongo_uri="mongodb://127.0.0.1:27967/?replicaSet=rsWorkbench"
    from simulation.online import configuration
    model_config = configuration()
    os.environ.pop("WORKBENCH_MODEL_KEY",None)
    # 模型写作主链路默认开启：根目录 .env 配置 DEEPSEEK_API_KEY 即可。
    # 如需完全离线确定性稿，可显式设置 WORKBENCH_REPORT_AI=0 后重启。
    writing = bool(model_config.key) and not model_config.test and os.environ.get("WORKBENCH_REPORT_AI", "1") != "0"
    writing_key = model_config.key if writing else ""
    os.environ.pop("WORKBENCH_RESEARCH_KEY", None)
    os.environ.update(PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1",PYTHONPATH=os.pathsep.join(
        str(ROOT/p) for p in ["","runtime/workbench/packages","derivreport","accounting"]),
        MONGO_URI=mongo_uri,MONGO_URL=mongo_uri,MONGO_DATABASE="workbench_runs",MONGO_DB="workbench_reports",
        REDIS_URL="redis://127.0.0.1:16387/0",REDIS_STREAM="workbench:runs",REDIS_GROUP="workbench-workers",
        HEDGE_ACCOUNTING_BASE_URL="",HAA_MODE="standalone",OPENAI_API_KEY="",DEEPSEEK_API_KEY="",
        WORKBENCH_MAIN_CHAIN_AI="0",
        JWT_SECRET=secrets.token_urlsafe(40),TYPST_BIN="python:typst",TYPST_VERSION=version("typst"),
        TYPST_CACHE="false",RENDER_BACKEND="typst",TYPST_TEMPLATE_DIR=str(ROOT/"derivreport/typst"),
        TYPST_WORK_ROOT=str(HOME/"reports/build"),MPLCONFIGDIR=str(HOME/"mpl"),
        NO_PROXY="127.0.0.1,localhost")
    processes={}
    with ExitStack() as resources:
        start("mongo",[str(mongod),"--dbpath",str(HOME/"mongo"),"--replSet","rsWorkbench","--bind_ip","127.0.0.1","--port","27967"])
        start("redis",[redis,"--bind","127.0.0.1","--port","16387","--appendonly","yes"],cwd=HOME/"redis")
        client=MongoClient("mongodb://127.0.0.1:27967/?directConnection=true",serverSelectionTimeoutMS=800)
        cache=Redis(host="127.0.0.1",port=16387,socket_timeout=1)
        wait_for(lambda:client.admin.command("ping"),"MongoDB")
        wait_for(cache.ping,"Redis")
        if not client.admin.command("hello").get("setName"):
            client.admin.command("replSetInitiate",{"_id":"rsWorkbench","members":[{"_id":0,"host":"127.0.0.1:27967"}]})
        wait_for(lambda:client.admin.command("hello").get("isWritablePrimary"),"MongoDB 副本集")
        def shutdown():
            try:
                if processes["redis"].poll() is None:
                    cache.shutdown(nosave=True)
            except Exception:
                pass
            try:
                if processes["mongo"].poll() is None:
                    client.admin.command("shutdown",force=True,timeoutSecs=2)
            except Exception:
                pass
            client.close()
        resources.callback(shutdown)
        for name,role,flags in [('relay','relay',[]),('live','worker',[]),('demo','worker',['--demo-fixture'])]:
            module(name,'orchestrator.backend.app.cli',role,*flags,WORKER_ID="workbench-"+name)
        main_ai = dict(DEEPSEEK_API_KEY=writing_key, WORKBENCH_MAIN_CHAIN_AI="1" if writing else "0")
        module("report","workbench.reports","api",cwd=HOME/"reports",WORKBENCH_AI_AVAILABLE="1" if writing_key else "0",
               DEEPSEEK_MODEL=model_config.model,DEEPSEEK_BASE_URL=model_config.endpoint,**main_ai)
        module("worker","workbench.reports","worker",cwd=HOME/"reports",WORKBENCH_RESEARCH_KEY=writing_key,
               DEEPSEEK_MODEL=model_config.model,DEEPSEEK_BASE_URL=model_config.endpoint,**main_ai)
        model_env = dict(WORKBENCH_MODEL_KEY=model_config.key,DEEPSEEK_MODEL=model_config.model,
                         DEEPSEEK_BASE_URL=model_config.endpoint,**main_ai)
        module("v3","workbench.tasks",**model_env)
        module("ledger","workbench.ledger","default","8792",cwd=HOME/"accounting",**model_env)
        module("derivative","derivative.frontend.serve","--port","8793","--workbench",WORKBENCH_MODEL_KEY=model_config.key,DEEPSEEK_MODEL=model_config.model)
        module("web","uvicorn","workbench.web:app","--host","127.0.0.1","--port","8790",**model_env)

        # RiskCase 模块服务（v36 增量，best-effort）：侧边栏「RiskCase 分析台」依赖；
        # 启动失败不阻塞工作台主链路（optional 集合放行，页面内给降级提示）。
        rc = ROOT/'riskcase/riskcase-app'
        npm = shutil.which('npm')
        if (rc/'package.json').is_file() and not port_up(8000):
            module('riskcase-api','uvicorn','src.lib.api:app','--host','127.0.0.1','--port','8000',cwd=rc)
        if (rc/'package.json').is_file() and npm and not port_up(3000):
            if (rc/'.next'/'BUILD_ID').is_file():
                start('riskcase-web',[npm,'run','start','--','--port','3000','--hostname','127.0.0.1'],cwd=rc)
            else:
                start('riskcase-web',[npm,'run','dev','--','--port','3000','--hostname','127.0.0.1'],cwd=rc)
        for name,port in [("web",8790),("report",8791),("ledger",8792),("derivative",8793)]:
            wait_for(lambda:listening(port),name)
        wait_for(ready, "工作台服务")
        show_workbench(open_browser)
        print("报告 reviewer / auditor，账簿副本 accountant / reviewer / auditor，密码见",secret)
        print("独立会计演示沿用原演示账号。按 Ctrl+C 结束。")
        optional={'riskcase-api','riskcase-web'}  # RiskCase 模块服务：退出不阻断主工作台
        while True:
            for name,proc in processes.items():
                if name in optional and proc.poll() is not None:
                    continue
                if proc.poll() is not None:
                    raise RuntimeError(f"{name} 已退出，见 {HOME}/logs/{name}.log")
            time.sleep(1)


if __name__ == "__main__":
    try:
        launch(open_browser="--open" in sys.argv[1:])
    except KeyboardInterrupt:
        pass
    except RuntimeError as exc:
        sys.exit(f"工作台启动提示：{exc}")
