"""Run the existing report graph in process, with local evidence and a simulated reviewer."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .prepare import TEST, digest_file, require, save


def remap_report(result, case, selected, a, b, signature):
    """Resolve only explicitly paired v3 references back to the original v1 IDs."""
    for source, converted, key in ((case, a, "case_bundle_id"), (selected, b, "derivative_bundle_id")):
        meta = converted["meta"]
        require(meta["source_v1_bundle_id"] == source["bundle_id"] and result[key] == meta["bundle_id"],
                "报告引用未指向本次转换的输入包")
        require(meta["classification"] == TEST and meta["task_id"] == source["task_id"] == result["task_id"]
                and meta["generation_id"] == source["generation_id"] == case["generation_id"]
                and meta["input_hash"] == source["input_hash"] == case["input_hash"], "任务、代次或输入摘要错配")
    require(b["meta"]["source_case_bundle_id"] == a["meta"]["bundle_id"] and
            selected["case_bundle_id"] == case["bundle_id"] and result["synthetic_flag"]
            and signature["task_id"] == case["task_id"] and result["outcome"] == "SUCCESS",
            "报告不属于本次仿真配对")
    return dict(task_id=case["task_id"], generation_id=case["generation_id"], company_id=case["company_id"],
                input_hash=case["input_hash"], classification=TEST, report_status="REPORT_READY",
                bundle_id=result["report_bundle_id"], report_bundle_id=result["report_bundle_id"],
                case_bundle_id=case["bundle_id"], derivatives_bundle_id=selected["bundle_id"],
                source_v3={"case":a["meta"]["bundle_id"], "derivatives":b["meta"]["bundle_id"]},
                report_version=signature["report_version"], pdf_sha256=signature["pdf_sha256"],
                outcome=result["outcome"], chapters=result["chapters"])


def generate(case, selected, a, b, *, checkpoint_store=None, reviewer=None, edition="detailed", online=False):
    from deriv_report.report_spec import REPORT_EDITION_LITE, normalize_edition
    from deriv_report.store.audit_package import verify_package
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import Command
    from worker.runner import build_compiled

    edition = normalize_edition(edition)
    task = case["task_id"]
    multi = task.startswith("SYN-MB-") and b.get("instrument", {}).get("instrument_type") == "MULTIBATCH"
    if multi:
        from orchestrator.backend.app.comparison import verify
        verify(case)
        verify(selected)
        require(b["model_runs"][0]["parameters"]["source_hash"] == selected["content_hash"], "比较包引用不符")
    else:
        require(task == "SYN_TASK_001", "仅支持冻结测试任务")
    cfg = {"configurable":{"thread_id":task}}
    graph = build_compiled(checkpoint_store or InMemorySaver())
    inputs = {"case_bundle_path":str(save("case-v3.json",a)),
              "derivative_bundle_path":str(save("derivative-v3.json",b))}
    hashes = {k:digest_file(v) for k,v in inputs.items()}
    if not reviewer:
        online_mode = bool(online)
        graph.invoke({"local_simulation":True, "online_mode":online_mode,
                  "task_id":task, "report_type":"SYNTHETIC_MULTIBATCH" if multi else "SYNTHETIC_FUTURES",
                  "report_edition":edition,
                  "input_refs":inputs, "debate_enabled":True,
                  "model_writing": online_mode and os.environ.get("WORKBENCH_MAIN_CHAIN_AI") == "1"
                                    and bool(os.environ.get("DEEPSEEK_API_KEY"))}, config=cfg)
    checkpoint = graph.get_state(cfg)
    draft = checkpoint.values
    save("checks.json", {k:draft.get(k) for k in ("verification_records","blocking","outcome","compile_log",
                                                   "gap_codes","removed_claims","debate_summary","sections")})
    require(draft.get("outcome") == "SUCCESS" and "review_gate" in checkpoint.next,
            "报告未就绪，请查看 checks.json")
    require(not draft.get("blocking") and not draft.get("injection_findings") and not draft.get("removed_claims"),
            "报告存在核验阻断或移除的主张，请查看 checks.json")
    result = json.loads(draft["result"])
    expected_chapters = 8 if edition == REPORT_EDITION_LITE else 12
    require(len(result["chapters"]) == expected_chapters
            and len({s["section_id"] for s in draft["sections"]}) == expected_chapters,
            "报告章节不完整")
    snap = json.loads(Path("verification-draft.json").read_text(encoding="utf-8"))
    require(snap["guard"]["ok"] and snap["anchors"]["total"] > 0 and not snap["anchors"]["invalid_count"]
            and draft.get("draft_pdf") and Path(draft["draft_pdf"]).is_file(),
            "草稿编译或核验未通过，请查看 verification-draft.json 与 checks.json")
    require(hashes == {k:digest_file(v) for k,v in inputs.items()}, "审核前输入已变更")
    if checkpoint_store and not reviewer:
        return draft
    final = graph.invoke(Command(resume={"decision":"approve","reviewer":reviewer or "仿真自动复核",
                          "signed_at":datetime.now(timezone.utc).isoformat()}), config=cfg)
    paths = final.get("output_paths") or {}
    save("publication.json", {"paths":paths, "log":final.get("compile_log")})
    require(not final.get("release_override") and not final.get("publish_blocked") and
            all(paths.get(k) and Path(paths[k]).is_file() for k in ("pdf","signature","audit_package","verify_sheet")),
            "报告发布或核查单生成失败，请查看 publication.json")
    signature = final["signature"]
    pdf = Path(paths["pdf"])
    audit = json.loads(Path(paths["audit_package"]).read_text(encoding="utf-8"))
    require(verify_package(audit) and audit["signature"] == signature and not audit["release_override"]
            and audit["verification"]["ok"] and audit["task_id"] == task
            and all(audit["sources"][k]["sha256"] == hashes[k] == digest_file(v) for k,v in inputs.items()),
            "审计包、输入或签署记录不匹配")
    verified = json.loads(Path("verification-final.json").read_text(encoding="utf-8"))
    require(verified["guard"]["ok"] and digest_file(pdf) == signature["pdf_sha256"], "最终核查或文件摘要异常")
    save("result-v3.json",result)
    envelope = remap_report(result,case,selected,a,b,signature)
    envelope["report_edition"] = edition
    if not multi:
        save("report-for-accounting.json",envelope)
    return envelope, pdf
