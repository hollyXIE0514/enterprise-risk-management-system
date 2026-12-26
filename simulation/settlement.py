"""Build a separate, post-decision replay package for the test ledger."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path

from .ledger import run_ledger
from .prepare import CASE_PATH, TEST, digest_file, read, require, save

LIMITS = ("仅供本机仿真。以连续行情代理到期结算。工具按毛结算减初始模型净值，"
          "不含点差、费用和融资。经营项目按同期限浮动业务净变动与指定吨数占比分摊，"
          "不计已有期货，不折现。对手方和评级为占位，相关性采用会计演练默认值 0.95。"
          "自动复核仅验证流程，不能用于真实记账。")


def package(case, bundle, report, result, pdf):
    from backend.app.derivative.simulation_settlement import measurements
    from orchestrator.backend.app.comparison import assemble, digest, seal, validate_pair, verify
    verify(case)
    verify(bundle)
    cid = bundle["selected_id"]
    require(cid not in (None, "BASELINE") and report["selected_id"] == cid
            and report["case_bundle_id"] == case["bundle_id"]
            and report["derivatives_bundle_id"] == bundle["bundle_id"]
            and report["comparison_hash"] == bundle["content_hash"]
            and report["pdf_sha256"] == digest_file(pdf)
            and all(report[k] == case[k] for k in ("company_id","generation_id","input_hash","task_id","classification")),
            "报告、指定或计量输入错配")
    expected = assemble(json.loads(read(CASE_PATH)), result, cid)
    require(digest(expected) == digest([case, bundle]), "计量与原比较包不一致")
    chosen = [deepcopy(p) for p in bundle["proposals"] if p["candidate_id"] == cid]
    values = measurements(result, cid, chosen)
    cutoff = max(p["structure"]["expiry"] for p in chosen)
    key = digest([report, values, cutoff])
    identity = dict(as_of=cutoff, input_hash=key, generation_id="REPLAY-"+key[:24])
    def derive(source):
        doc = {k:v for k,v in source.items() if k not in ("content_hash", "bundle_id")}
        return dict(doc, parent_bundle_id=source["bundle_id"], **identity)

    later = derive(case)
    later["as_of_provenance"] = "合成期后回放截止日，资料及指定日仍见原包"
    seal(later, "CASE-REPLAY-")
    part = derive(bundle)
    for name in ("comparisons", "protocol", "sensitivity", "focus_id", "candidate_count", "eligible_count"):
        part.pop(name)
    part.update(case_bundle_id=later["bundle_id"], proposals=chosen, model_runs=[], exposures=[],
                designation_date=case["as_of"], simulation_limits=LIMITS)
    for p in chosen:
        e = deepcopy(next(x for x in bundle["exposures"] if x["exposure_id"] == p["exposure_id"]))
        offer = p["structure"]
        sales = e["net_sensitive_tonnes"] > 0
        e["hedged_item"] = dict(kind="forecast", account="主营业务收入" if sales else "存货",
                               hedge_type="cash_flow", maturity=e["maturity"], designated_on=case["as_of"])
        part["exposures"].append(e)
        p["contract_terms"] = dict(contract_id=p["contract_id"], start=case["as_of"], end=e["maturity"],
            notional=offer["quantity_tonnes"], notional_unit="tonne", currency="CNY",
            instrument_kind="futures" if offer["product"] == "FUTURE" else "option",
            counterparty="仿真对手方", credit_rating="仿真未评级", description="碳酸锂"+p["label"],
            direction="防跌" if sales else "防涨", settlement="合成到期现金结算", components=p["components"])
        p["model_run_id"] = "REPLAY-"+p["model_run_id"]
        part["model_runs"].append(dict(model_run_id=p["model_run_id"], input_hash=key,
            validation_status="CHECKED", classification=TEST, market_as_of=e["maturity"],
            model_version="SYNTHETIC_EXPIRY_V1", results=values[p["proposal_id"]]))
    seal(part, "REPLAY-")
    require(not validate_pair(later, part), "期后配对不一致")
    # Keep the immutable decision report and explicitly link its accounting projection.
    handoff = dict(report, source_report=report, case_bundle_id=later["bundle_id"],
                   derivatives_bundle_id=part["bundle_id"], projection="SYNTHETIC_EXPIRY", **identity)
    return later, part, handoff


def settle(case, bundle, report, result, pdf):
    later, part, handoff = package(case, bundle, report, result, pdf)
    save("report-for-accounting.json", handoff)
    receipt, export = run_ledger(later, part, handoff)
    return summarize(case, part, receipt, export, later["as_of"])


def summarize(case, part, receipt, export, cutoff, limits=LIMITS):
    notes = ["> " + limits]
    rows, journals = [], []
    for proposal, model, imported in zip(part["proposals"], part["model_runs"], receipt["relations"], strict=True):
        rel = next(r for r in export["relations"] if r["relationId"] == imported["relationId"])
        measurement = rel["measurement"]
        require(all(Decimal(str(measurement[k])) == Decimal(model["results"][key]["value"])
                    for k,key in (("instrumentFV","instrument_fv"),("hedgedPV","hedged_pv")))
                and rel["designationDate"] == case["as_of"] and rel["document"]["validation"]["passed"],
                "计量、指定日或会计备忘录不匹配")
        journal, = rel["journals"]
        def total(key):
            return sum(Decimal(str(line[key])) for line in journal["lines"])
        require(journal["status"] == "reviewed" and total("debit") == total("credit") > 0, "凭证未复核或借贷不平")
        journals.append(dict(relation_id=rel["relationId"], journal=journal))
        notes.append(rel["document"]["markdown"])
        rows.append(dict(relation_id=rel["relationId"], product=proposal["product_type"],
                         expiry=model["market_as_of"], tonnes=proposal["contract_terms"]["notional"],
                         legs=len(proposal["components"]), eligible_tonnes=imported["eligibleQuantity"],
                         conclusion=rel["effectiveness"]["conclusion"], measurement=measurement,
                         journal=journal["status"], balanced_cny=str(total("debit"))))
    Path("会计备忘录.md").write_text("\n\n---\n\n".join(notes), encoding="utf-8")
    save("journal.json", dict(classification=TEST, task_id=case["task_id"], selected_id=part["selected_id"],
                              generation_id=part["generation_id"], relations=journals))
    return dict(status=export["status"], bundle_id=export["bundle_id"], generation_id=part["generation_id"],
                cutoff=cutoff, relations=rows, limits=limits)
