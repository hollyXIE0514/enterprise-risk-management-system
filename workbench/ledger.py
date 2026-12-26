"""Launch the accounting console with an isolated ledger and an opt-in writer."""
import sqlite3
import sys
from uuid import uuid4
from pathlib import Path
from contextlib import closing

from .archive import HOME, checked, load, read


def _seed_market(conn):
    """Ensure the task ledger has a local market snapshot for the accounting console."""
    if conn.execute("SELECT COUNT(*) FROM market_data").fetchone()[0]:
        return
    for source in (HOME/"accounting/default.sqlite", HOME.parent/"accounting/server/haa.db"):
        if not source.exists() or source.resolve() == Path(conn.execute("PRAGMA database_list").fetchone()[2]).resolve():
            continue
        try:
            with closing(sqlite3.connect(source)) as src:
                rows = src.execute(
                    "SELECT kind, key, value, as_of, source, fetched_at FROM market_data"
                ).fetchall()
        except sqlite3.Error:
            continue
        if rows:
            conn.executemany(
                "INSERT OR REPLACE INTO market_data (kind, key, value, as_of, source, fetched_at) VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )
            return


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
        _seed_market(conn)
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
