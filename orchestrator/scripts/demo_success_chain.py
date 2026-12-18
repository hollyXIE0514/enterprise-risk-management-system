"""成功样例演示脚本：跑通合成三包链路并打印报告与倒查链。

SYNTHETIC ONLY。数据写入独立的一次性数据库（risk_demo_<随机后缀>），不影响
risk_dev 与任何真实/演示任务。运行：

    backend/.venv/bin/python scripts/demo_success_chain.py           # 定量链（期货量化+期权停估）
    backend/.venv/bin/python scripts/demo_success_chain.py --qualitative  # 定性链

打印内容：任务状态、12 章报告正文要点、"报告 → 三包 → 模型字段"倒查链、
契约检查结果。所有内容带 SYNTHETIC 标记，不是任何真实企业的事实。
"""

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pymongo import MongoClient  # noqa: E402
from redis import Redis  # noqa: E402

from app.mongo_repository import MongoRunRepository  # noqa: E402
from app.synthetic_pipeline import qualitative_pipeline, synthetic_pipeline  # noqa: E402
from app.worker import RunWorker  # noqa: E402

LINE = "=" * 72


def banner(text):
    print(f"\n{LINE}\n  {text}\n{LINE}")


def main():
    qualitative = "--qualitative" in sys.argv
    uri = "mongodb://127.0.0.1:27018/?replicaSet=rsDev"
    client = MongoClient(uri, serverSelectionTimeoutMS=3000)
    client.admin.command("ping")
    db = client[f"risk_demo_{uuid.uuid4().hex[:8]}"]
    repo = MongoRunRepository(db)
    repo.ensure_indexes()

    pipeline = qualitative_pipeline(as_of="2026-10-29") if qualitative else synthetic_pipeline(as_of="2026-10-29")
    chain_name = "定性链（R2：敞口缺失，仅定性）" if qualitative else "定量链（P1：期货量化+期权停估）"

    banner(f"成功样例演示 · {chain_name} · 数据库 {db.name}（一次性演示库，SYNTHETIC 数据）")
    run = repo.create("湖南裕能", f"demo-key-{uuid.uuid4().hex[:8]}", f"run-{uuid.uuid4().hex[:8]}", "gen-demo001")
    print(f"任务创建: {run.task_id}")
    print(f"  主体自动确认: {run.company_id}（{run.identity_status}）")

    assert repo.claim_created(run.task_id, run.generation_id, "demo-printer",
                              input_hash=run.input_hash, lease_token="demo-token")
    produced: dict = {}
    expected = "RESEARCHING"
    labels = {"riskcase": "阶段 1 RiskCase", "derivative": "阶段 2 Derivative", "derivreport": "阶段 3 DerivReport"}
    for spec in pipeline:
        doc, _ = spec.fn(run, dict(produced))
        violations = RunWorker._chain_violations(doc, produced)
        assert not violations, violations
        assert repo.submit_stage_bundle(
            run.task_id, run.generation_id, "demo-printer", "demo-token", run.input_hash,
            expected, spec.next_status, stage_key=spec.stage_key, collection=spec.collection, doc=doc)
        print(f"  {labels[spec.stage_key]}: 包 {doc['bundle_id']} 已落库（事务内推进状态 → {spec.next_status}）")
        produced[doc["kind"]] = doc
        expected = spec.next_status
    assert repo.submit_stage_bundle(
        run.task_id, run.generation_id, "demo-printer", "demo-token", run.input_hash,
        expected, "REPORT_READY", terminal=True, report_status="REPORT_READY")

    task = repo.get(run.task_id)
    print(f"  终态: {task.status} / 报告 {task.report_status}")

    # ── 报告正文 ──
    report = repo.stage_bundle("deriv_report_results", run.task_id, run.generation_id)
    banner(f"报告正文（{report['report_type']} · {report['report_status']} · 全文 SYNTHETIC）")
    for chapter in report["chapters"]:
        num, title = chapter["chapter_number"], chapter["title"]
        if chapter["status"] == "CONTENT":
            print(f"  第 {num:>2} 章 {title}：{chapter['content'][:46]}…")
        else:
            gap = chapter.get("gap") or {}
            print(f"  第 {num:>2} 章 {title}：[GAP] {gap.get('description', '')[:40]}")
            print(f"        所需输入：{gap.get('needed_inputs', '')}；下一步：{gap.get('next_action', '')}")

    # ── 倒查链 ──
    banner("倒查链：报告 → 三包 → 模型字段（同一冻结输入）")
    case = repo.stage_bundle("case_analysis_bundles", run.task_id, run.generation_id)
    deriv = repo.stage_bundle("derivatives_bundles", run.task_id, run.generation_id)
    print(f"  报告 {report['bundle_id']}")
    print(f"    └─ case_bundle_id       → {report['case_bundle_id']}  {'✓ 与 RiskCase 包一致' if report['case_bundle_id'] == case['bundle_id'] else '✗ 不一致!'}")
    print(f"    └─ derivatives_bundle_id → {report['derivatives_bundle_id']}  {'✓ 与 Derivative 包一致' if report['derivatives_bundle_id'] == deriv['bundle_id'] else '✗ 不一致!'}")
    print(f"    └─ 信封一致性（task/主体/代次/输入哈希六字段）: "
          f"{'✓ 全部一致' if all(report.get(k) == case.get(k) for k in ('task_id', 'company_id', 'generation_id', 'input_hash')) else '✗'}")
    for branch in report["branch_statuses"]:
        print(f"    └─ 分支 {branch['proposal_id']} = {branch['branch_status']}")
    for mr in deriv.get("model_runs", []) or []:
        print(f"    └─ 模型运行 {mr['model_run_id']}（{mr['model_version']}，行情基准日 {mr['market_as_of']}，核验 {mr['validation_status']}）")
        for key, value in (mr.get("results") or {}).items():
            print(f"         {key} = {value.get('value')} {value.get('unit')}")
        if mr.get("limitations"):
            print(f"         限制声明：{'；'.join(mr['limitations'])}")
    for mapping in report.get("claim_mappings", []) or []:
        print(f"    └─ 主张 {mapping['claim_id']}（第 {mapping['chapter_number']} 章）→ 锚类型 {mapping['anchor_type']} → {mapping['anchor_id']}")

    violations = RunWorker._chain_violations(report, {"CaseAnalysisBundle": case, "DerivativesBundle": deriv})
    banner("契约检查结果")
    print(f"  跨包契约检查（check_chain）: {'通过，0 项违规' if not violations else violations}")
    print(f"\n  清理演示库（如需）: mongosh --port 27018 --eval 'db.getSiblingDB(\"{db.name}\").dropDatabase()'")
    print("  注：本链路全部内容为 SYNTHETIC 合成样例，不代表任何真实企业。")
    client.close()


if __name__ == "__main__":
    main()
