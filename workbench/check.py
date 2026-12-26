"""Integration smoke test against the local simulation services only."""
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError
import json
import time

from .archive import HOME

http=build_opener(ProxyHandler({}))


def call(port, path, body=None, token="", raw=False):
    req=Request(f"http://127.0.0.1:{port}"+path,
        None if body is None else json.dumps(body).encode(),
        headers={"Content-Type":"application/json","X-Workbench":"open","Authorization":"Bearer "+token})
    try:
        with http.open(req,timeout=38) as response:
            data=response.read()
    except HTTPError as exc:
        print(port,path,exc.code,exc.read()[:180])
        raise
    return data if raw else json.loads(data)


def preset_login(port, name, expected=200, origin=None):
    base = f"http://127.0.0.1:{port}"
    request = Request(base + "/api/workbench/login",
                      data=json.dumps({"username": name}).encode(),
                      headers={"Origin": origin or base, "X-Workbench": "login",
                               "Content-Type": "application/json"})
    try:
        with http.open(request, timeout=10) as response:
            assert response.status == expected
            data = json.load(response)
            assert data["token"]
            assert data["principal" if port == 8791 else "user"]["role"] == name
            assert "password" not in data
            return data["token"]
    except HTTPError as exc:
        if exc.code != expected:
            raise


def check():
    assert call(8790,"/api/v1/health/ready")["status"]=="ready"
    items=call(8790,"/desk/archive")["items"]
    print(len(items),"runs")
    stamp=next((x["stamp"] for x in items if x["relations"]==2 and x.get("edition")=="lite"),
               next(x["stamp"] for x in items if x["relations"]==2))
    path="/desk/archive/"+stamp
    summary=call(8790,path)
    from deriv_report.report_spec import REPORT_EDITION_LITE, spec_for_edition

    edition=summary.get("edition") or (summary.get("summary") or {}).get("report_edition") or "detailed"
    spec=spec_for_edition(edition)
    expected_chapters=[c.chapter_id for c in spec]
    expected_sections=sum(len(c.sections) for c in spec)
    expected_figures=sum(1 for c in spec for b in c.deterministic_blocks if "figure" in b)
    expected_tables=10 if edition==REPORT_EDITION_LITE else 7
    for name in summary["files"]:
        data=call(8790,path+"/file/"+name,raw=True)
        assert data and (name not in ("report","sheet") or data.startswith(b"%PDF-"))
    print("verified",stamp)
    creds=dict(username="reviewer",password=(HOME/"local-access.txt").read_text(encoding="utf8"))
    assert call(8791,"/api/auth/login",creds)["token"]
    token=preset_login(8791,"reviewer")
    preset_login(8791,"admin",403)
    preset_login(8791,"reviewer",403,origin="http://127.0.0.1:8790")
    task=call(8791,"/desk/"+stamp,{},token)["task_id"]
    port=call(8790,path+"/ledger",{})["port"]
    ledger_token=call(port,"/api/login",creds)["token"]
    account_token=preset_login(port,"accountant")
    assert call(port,"/api/bootstrap",token=account_token)["user"]["role"]=="accountant"
    call(port,"/api/logout",{},account_token)
    preset_login(port,"admin",403)
    preset_login(port,"accountant",403,origin="http://127.0.0.1:8790")
    print("local presets verified")
    relations=call(port,"/api/bootstrap",token=ledger_token)["relations"]
    print("accounting",len(relations))
    assert {r["id"] for r in relations}==set(summary["journals"])
    for r in relations:
        base="/api/relations/"+r["id"]
        assert call(port,base+"/memo.docx",token=ledger_token,raw=True).startswith(b"PK")
        assert call(port,base+"/reserve.csv",token=ledger_token,raw=True)
    print("DOCX & CSV verified")
    for page in ["/editor/"+task,"/verify/"+task,"/login","/?task="+task]:
        assert b"<html" in call(8791,page,raw=True)
    for _ in range(45):
        row=call(8791,"/api/tasks/"+task,token=token)
        if row["status"] not in ("RUNNING","QUEUED"):
            break
        time.sleep(1)
    print("report",task,row["status"])
    assert row["status"] in ("REPORT_READY","FINAL")
    for name in ["draft","verification","versions","reviews","report"]:
        assert call(8791,"/api/tasks/"+task+"/"+name,token=token,raw=True)
    draft=call(8791,"/api/tasks/"+task+"/draft",token=token)
    blocks=draft["doc_model"]["blocks"]
    assert (row.get("report_edition") or "detailed")==edition, (row.get("report_edition"), edition)
    assert [b["chapter_id"] for b in blocks if b["type"]=="chapter"]==expected_chapters
    if draft["edit_round"]==0:
        assert sum(b["type"]=="paragraph" for b in blocks)==sum(len(c["body"]) for c in summary["chapters"])
    if ("-v3" in task or edition==REPORT_EDITION_LITE) and draft["edit_round"]==0:
        assert len({b["section_id"] for b in blocks if b.get("section_id")})==expected_sections
        assert sum(b["type"]=="figure" for b in blocks)==expected_figures
        assert sum(b["type"]=="table" for b in blocks)>=expected_tables
        print("research sections and exhibits verified", edition)
    assert {b["type"] for b in blocks} >= {"table","figure","paragraph"}
    assert call(8791,"/api/tasks/"+task+"/draft-pdf",token=token,raw=True).startswith(b"%PDF-")
    print("draft PDF verified")
    for row in items:
        if not row["relations"] and row["multi"]:
            assert "accounting" not in call(8790,"/desk/archive/"+row["stamp"])["files"]
    print("OK")


if __name__=="__main__":
    check()
