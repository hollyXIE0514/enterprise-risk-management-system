"""Run the accounting service's business functions in a fresh local SQLite database."""
from contextlib import closing
from decimal import Decimal
from pathlib import Path
import secrets

from .prepare import TEST, require, save


def run_ledger(case, part, report, *, designation=None):
    from server import auth, bundles, db, service
    from orchestrator.backend.app.accounting import accounting_input_report, build_accounting_payload

    require(part["classification"] == report["classification"] == TEST and report["report_status"] == "REPORT_READY",
            "会计只接收本次已核验的仿真报告")
    for key in ("task_id", "generation_id", "company_id", "input_hash"):
        require(report[key] == case[key] == part[key], f"会计交接键不一致 {key}")
    hard, warnings = accounting_input_report(case, part)
    require(not hard and not warnings, f"选中分支仍存在缺口 {hard} {warnings}")
    payload = build_accounting_payload(case["task_id"], case, part, report)
    save("accounting-input.json",payload)
    target = Path("simulation.sqlite").resolve()
    require(not target.exists(), "禁止覆盖现有账簿")
    with closing(db.init(target, demo=False, admin_password=secrets.token_urlsafe(18))) as conn:
        def user(role, label):
            password = secrets.token_urlsafe(18)
            auth.create_user(conn, "SIM-"+role, role, label, role, password)
            return auth.authenticate(conn, role, password)
        accountant = user("accountant","仿真会计")
        reviewer = user("reviewer","仿真复核")
        receipt = bundles.import_package(conn, payload, accountant)
        save("import.json",receipt)
        require(receipt["status"] == "READY_FOR_REVIEW" and not receipt["gaps"], "导入存在缺口")
        ids = [item["relationId"] for item in receipt["relations"]]
        require(len(ids) == len(set(ids)) == len(part["proposals"]), "会计关系数量不匹配")
        for rid in ids:
            service.approve(conn, rid, reviewer, "approved", designation or "仅供本地仿真")
            service.run_test(conn, rid, actor=accountant["name"])
            service.generate_entries(conn,rid,accountant)
            if not designation:
                service.review_entries(conn,rid,reviewer)
        export = bundles.export_bundle(conn,ids)
    export["classification"] = TEST
    return checked_export(case, part, report, receipt, export)


def checked_export(case, part, report, receipt, export):
    ids = [item["relationId"] for item in receipt["relations"]]
    save("accounting.json",export)
    require(export["status"] == "READY_FOR_REVIEW" and not export["data_gaps"] and
            export["report_bundle_id"] == report["bundle_id"] and export["derivatives_bundle_id"] == part["bundle_id"]
            and export["case_bundle_id"] == case["bundle_id"], "会计导出有缺口或引用错配")
    require({r["relationId"] for r in export["relations"]} == set(ids), "导出关系错配")
    return receipt, export


def account(case, part, report):
    receipt, export = run_ledger(case, part, report)
    relationship, = receipt["relations"]
    rid = relationship["relationId"]
    rel, = export["relations"]
    journal, = rel["journals"]
    def amount(field):
        return sum(Decimal(str(line[field])) for line in journal["lines"])
    pv = Decimal(str(part["model_runs"][0]["results"]["instrument_fv"]["value"]))
    require(journal["status"] == "reviewed" and amount("debit") == amount("credit") == abs(pv)
            and Decimal(str(rel["measurement"]["reserve"])) == pv, "凭证借贷或储备金额不匹配")
    require(rel["document"]["validation"]["passed"],"会计备忘录核验失败")
    Path("会计备忘录.md").write_text("> 仿真演练，不能用于真实记账。\n\n"+rel["document"]["markdown"],encoding="utf-8")
    save("journal.json",dict(classification=TEST, task_id=case["task_id"],relation_id=rid, journal=journal))
    return dict(bundle_id=export["bundle_id"], status=export["status"], journal=journal["status"],
                reserve=rel["measurement"]["reserve"], conclusion=rel["effectiveness"]["conclusion"],
                ratio=rel["ratio"], eligible_tonnes=relationship["eligibleQuantity"])
