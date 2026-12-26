"""Launch the accounting console with an isolated ledger and an opt-in writer."""
import sqlite3
import sys
from uuid import uuid4
from contextlib import closing

from .archive import HOME, checked, load, read


def prepare(stamp):
    from server import auth, db
    folder,s=load(stamp,True)
    if not (s["accounting"].get("relations") or s["accounting"].get("journal")):
        raise ValueError("没有会计关系")
    target=HOME/"accounting"/(stamp+".sqlite")
    expected=read(checked(folder,"accounting.json"))
    if expected["task_id"]!=s["task_id"] or expected["report_bundle_id"]!=s["report_bundle"]:
        raise ValueError("账簿与任务不符")
    fresh = not target.exists()
    # Publish a new copy only after its role configuration is committed.
    working=target.with_suffix("."+uuid4().hex+".sqlite") if fresh else target
    if fresh:
        path=checked(folder,"simulation.sqlite")
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as src:
            relations={r[0] for r in src.execute("SELECT id FROM hedge_relation")}
            if relations!={r["relationId"] for r in expected["relations"]}:
                raise ValueError("账簿关系不符")
            with closing(sqlite3.connect(working)) as dest:
                src.backup(dest)
    with closing(db.init(working,demo=False)) as conn:
        password=(HOME/"local-access.txt").read_text(encoding="utf8")
        ids=[row[0] for row in conn.execute("SELECT id FROM entity")]
        for role,label in [("accountant","仿真会计"),("reviewer","仿真复核"),("auditor","仿真审计"),("admin","仿真管理")]:
            row=conn.execute("SELECT id FROM app_user WHERE username=?",(role,)).fetchone()
            if fresh and not row:
                auth.create_user(conn,"DESK-"+role,role,label,role,password,ids)
            elif fresh:
                auth.set_password(conn,row[0],password)
                auth.set_entities(conn,row[0],ids)
        # 任务没有显式期间时，用主估值日期范围生成待确认期间；已有设置永不覆盖。
        from server.reporting import ensure_reporting_period, reporting_window
        from server.disclosure_template import seed_disclosure_template
        acct=s.get("accounting") or {}
        hints={"periodStart":acct.get("periodStart") or s.get("periodStart"),
               "periodEnd":acct.get("periodEnd") or s.get("periodEnd"),
               "period":acct.get("period") or s.get("period")}
        ensure_reporting_period(conn, hints)
        seed_disclosure_template(conn, reporting_window(conn)["period"])
        conn.commit()
    if fresh:
        working.rename(target)
    return target


if __name__=="__main__":
    from server import app
    from .accounting_ai import explain
    app.Handler.assistant_writer = staticmethod(explain)
    stamp,port=sys.argv[1:]
    target=HOME/"accounting/default.sqlite" if stamp=="default" else prepare(stamp)
    app.main(["--db",str(target),"--host","127.0.0.1","--port",port])
