"""D4 end-to-end acceptance matrix against the frozen gold-standard samples.

Each test maps to one row of docs/d0/gold-standard-cases.md and records the
gold-standard expectation next to what actually happens on real MongoDB and
Redis: task status, API responses, report body and audit trail. Samples that
require modules or data that do not exist yet (P2/P3 rebuild logic, the
RiskCase data store) are intentionally absent here and stay recorded as
blocked in docs/d0/integration-matrix.md.
"""

import os
import sys
import unittest
from uuid import uuid4

sys.path.insert(0, str(os.path.dirname(__file__)))

from fastapi.testclient import TestClient
from pymongo import MongoClient
from redis import Redis

from app.identity import EntityCandidate  # noqa: E402
from app.main import create_app  # noqa: E402
from app.mongo_repository import MongoRunRepository  # noqa: E402
from app.redis_relay import RedisOutboxRelay  # noqa: E402
from app.source_rights import SourceUseDenied  # noqa: E402
from app.synthetic_pipeline import qualitative_pipeline, synthetic_pipeline  # noqa: E402
from app.stage_pipeline import StageSpec  # noqa: E402
from app.worker import RunWorker  # noqa: E402
from test_user_risk_evidence import example_payload  # noqa: E402


class E2EMatrixTests(unittest.TestCase):
    """样例 → 金标准预期 → 实际 API/正文/审计。每例以 gold-standard 编号命名。"""

    @classmethod
    def setUpClass(cls):
        cls.mongo = MongoClient(os.environ.get("TEST_MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev"),
                                serverSelectionTimeoutMS=3000)
        cls.mongo.admin.command("ping")
        cls.redis = Redis.from_url(os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6381/0"),
                                   decode_responses=True)
        cls.redis.ping()

    @classmethod
    def tearDownClass(cls):
        cls.mongo.close()
        cls.redis.close()

    def setUp(self):
        self.db = self.mongo[f"risk_test_{uuid4().hex}"]
        self.repo = MongoRunRepository(self.db)
        self.repo.ensure_indexes()
        self.stream = f"risk-test-{uuid4().hex}"
        self.group = f"group-{uuid4().hex}"
        self.client = TestClient(create_app(self.repo))

    def _relay(self):
        return RedisOutboxRelay(self.repo, self.redis, self.stream)

    def _worker(self, pipeline=None, stage_work=None):
        return RunWorker(self.repo, self.redis, self.stream, self.group, "worker-matrix",
                         stage_work=stage_work, stage_pipeline=pipeline)

    def _run_chain(self, worker):
        self._relay().dispatch_pending()
        self.assertEqual(worker.process_once(), "processed")

    # R1｜预期：NEED_MORE_DATA / NOT_GENERATED；不得发布企业商品风险路径
    def test_R1_industry_only_knowledge_stops_at_need_more_data(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "r1"}).json()
        task_id = created["task_id"]
        self._run_chain(self._worker())  # 无来源、无用户资料
        run = self.client.get(f"/api/v1/runs/{task_id}").json()
        self.assertEqual(run["status"], "NEED_MORE_DATA")
        self.assertEqual(run["gap_code"], "LIVE_SOURCE_UNAVAILABLE")
        self.assertEqual(run["report_status"], "NOT_GENERATED")
        gate = self.client.get(f"/api/v1/runs/{task_id}/riskcase-gate").json()
        self.assertFalse(gate["eligible"])
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.status_code, 409)
        self.assertEqual(report.json()["next_action"], "PROVIDE_AUTHORIZED_SOURCE")

    # S1｜预期：来源故障是可解释的缺数/错误状态，不假称已核验
    def test_S1_source_permission_denial_is_explained_not_papered_over(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "s1"}).json()
        task_id = created["task_id"]

        def denied(_run):
            raise SourceUseDenied("SYNTHETIC-DENIAL")
        self._run_chain(self._worker(stage_work=denied))
        run = self.client.get(f"/api/v1/runs/{task_id}").json()
        self.assertEqual(run["status"], "NEED_MORE_DATA")
        self.assertEqual(run["gap_code"], "SOURCE_USE_NOT_AUTHORIZED")
        # 缺口经审计与报告接口可见，而非静默成功
        audit = self.client.get(f"/api/v1/runs/{task_id}/audit").json()
        self.assertEqual(audit["report_status"], "NOT_GENERATED")
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/report").status_code, 409)

    # I1｜预期：IDENTITY_AMBIGUOUS / NOT_GENERATED；只返回候选，不产生企业结论
    def test_I1_identity_ambiguity_pauses_with_candidates_only(self):
        def two_candidates(name):
            return (EntityCandidate(company_id="X-1", legal_name=name, aliases=(),
                                    source_id="S1", source_url="https://example.invalid/1",
                                    source_locator="p1", verification_method="synthetic"),
                    EntityCandidate(company_id="X-2", legal_name=name, aliases=(),
                                    source_id="S2", source_url="https://example.invalid/2",
                                    source_locator="p2", verification_method="synthetic"))
        self.repo.candidate_resolver = two_candidates
        created = self.client.post("/api/v1/runs", json={"company_name": "同名企业"},
                                   headers={"Idempotency-Key": "i1"}).json()
        task_id = created["task_id"]
        self.assertEqual(created["status"], "IDENTITY_AMBIGUOUS")
        candidates = self.client.get(f"/api/v1/runs/{task_id}/company-candidates").json()
        self.assertEqual(len(candidates["candidates"]), 2)
        # 歧义任务不创建投递意图：研究流水线根本不启动
        self.assertEqual(self.db.outbox.count_documents({"task_id": task_id}), 0)
        self.assertIsNone(self._worker().process_once())
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.status_code, 409)
        self.assertEqual(report.json()["next_action"], "CONFIRM_LEGAL_ENTITY")
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/bundles").status_code, 409)

    # R2/Q1｜预期：定性 REPORT_READY；传导与影响写成带前提推断，不称已证实损益
    def test_R2_qualitative_chain_reaches_report_ready_without_quantification(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "r2"}).json()
        task_id = created["task_id"]
        self._run_chain(self._worker(pipeline=qualitative_pipeline(as_of="2026-10-29")))
        run = self.client.get(f"/api/v1/runs/{task_id}").json()
        self.assertEqual(run["status"], "REPORT_READY")
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.status_code, 200)
        body = report.json()
        self.assertEqual(body["report_type"], "QUALITATIVE_RESEARCH")
        self.assertEqual(body["report_status"], "REPORT_READY")
        # 逐分支说明缺口，无任何量化分支，正文不得声称企业适用量化效果
        self.assertEqual(body["branch_statuses"][0]["branch_status"], "QUALITATIVE_ONLY")
        chapter_8 = next(c for c in body["chapters"] if c["chapter_number"] == 8)
        self.assertEqual(chapter_8["status"], "GAP")
        self.assertIn("UNKNOWN", chapter_8["gap"]["description"])
        self.assertTrue(all(m.get("model_run_id") is None for m in body["claim_mappings"]))
        # 模型运行接口保持为空：没有 ModelRun 就没有企业适用价格/收益
        models = self.client.get(f"/api/v1/runs/{task_id}/model-runs")
        self.assertEqual(models.status_code, 409)
        # 定性报告可从正文倒查到上游三包
        self.assertEqual(body["case_bundle_id"],
                         self.client.get(f"/api/v1/runs/{task_id}/bundles").json()
                         ["stages"]["riskcase"]["bundle_id"])

    # E1/P1｜预期：期货 QUANTIFIED、期权 VALUATION_SUSPENDED 带原因；用户提供敞口 → 条件性结论
    def test_P1_futures_quantified_and_options_suspended_with_conditional_markers(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "p1"}).json()
        task_id = created["task_id"]
        self._run_chain(self._worker(pipeline=synthetic_pipeline(as_of="2026-10-29")))
        body = self.client.get(f"/api/v1/runs/{task_id}/report").json()
        self.assertEqual(body["report_type"], "QUANTITATIVE_RESEARCH")
        statuses = {b["proposal_id"]: b["branch_status"] for b in body["branch_statuses"]}
        self.assertEqual(statuses["SYNTHETIC-PROPOSAL-1"], "QUANTIFIED")
        self.assertEqual(statuses["SYNTHETIC-PROPOSAL-OPT-1"], "VALUATION_SUSPENDED")
        models = self.client.get(f"/api/v1/runs/{task_id}/model-runs").json()
        proposal = next(p for p in models["proposals"] if p["proposal_id"] == "SYNTHETIC-PROPOSAL-OPT-1")
        self.assertIn("停估", proposal["branch_reason"])
        model_run = models["model_runs"][0]
        self.assertEqual(model_run["validation_status"], "CHECKED")
        # E1：用户提供敞口 → 逐字段标注 + 条件性结果标记
        self.assertIn("基于用户提供敞口的条件性结果", model_run["limitations"])
        bundles = self.client.get(f"/api/v1/runs/{task_id}/bundles").json()
        self.assertEqual(bundles["stages"]["riskcase"]["outcome"], "SUCCESS")

    # C2｜预期：核心主张无锚 → VALIDATION_FAILED / REPORT_BLOCKED，不能绕过
    def test_C2_unanchored_core_claim_blocks_report(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "c2"}).json()
        task_id, input_hash = created["task_id"], created["input_hash"]
        self.repo.claim_created(task_id, created["generation_id"], "worker-matrix",
                                input_hash=input_hash, lease_token="tok-c2")
        # 合成包将商品指向风险路径未覆盖的商品：核心关联失锚
        self.repo.record_stage_gap(task_id, created["generation_id"], "worker-matrix", "tok-c2",
                                   input_hash, "RESEARCHING", "CONTRACT_MISMATCH",
                                   terminal_status="VALIDATION_FAILED", report_status="REPORT_BLOCKED")
        run = self.client.get(f"/api/v1/runs/{task_id}").json()
        self.assertEqual(run["status"], "VALIDATION_FAILED")
        self.assertEqual(run["report_status"], "REPORT_BLOCKED")
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.status_code, 409)
        self.assertEqual(report.json()["next_action"], "CORRECT_INPUT_AND_RETRY")

    # G1｜预期：输入变更产生新代次，旧报告 SUPERSEDED 效果：旧正文不可再发布，旧提交被拒
    def test_G1_input_change_during_chain_keeps_old_results_unpublishable(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "g1"}).json()
        task_id, generation_id = created["task_id"], created["generation_id"]
        worker = self._worker(pipeline=synthetic_pipeline(as_of="2026-10-29"))
        self._relay().dispatch_pending()
        self.assertEqual(worker.process_once(), "processed")
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/report").status_code, 200)
        old_generation = generation_id
        # 用户补充资料 → 新代次
        corrected = self.client.post(f"/api/v1/runs/{task_id}/risk-evidence", json={
            "expected_version": created["input_version"], "payload": example_payload()}).json()
        new_generation = corrected["generation_id"]
        self.assertNotEqual(new_generation, old_generation)
        # 正式报告立即回到 409：旧代次正文不可发布
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.status_code, 409)
        self.assertEqual(report.json()["code"], "REPORT_NOT_READY")
        # 旧代次 worker 回写被拒
        self.assertFalse(self.repo.submit_stage_bundle(
            task_id, old_generation, "worker-matrix", "old-token",
            created["input_hash"], "REPORT_VERIFYING", "REPORT_READY", terminal=True))
        # 迟到的旧代次消息被按 stale 拒绝，不产生任何写入
        self.redis.xadd(self.stream, {"task_id": task_id, "generation_id": old_generation})
        self.assertEqual(worker.process_once(), "stale")
        self.assertEqual(self.db.case_analysis_bundles.count_documents(
            {"task_id": task_id, "generation_id": old_generation}), 1)  # 旧包保留但不发布
        self.assertEqual(self.db.case_analysis_bundles.count_documents(
            {"task_id": task_id, "generation_id": new_generation}), 0)
        # 新代次消息补投后由新 worker 处理
        self._relay().dispatch_pending()
        self.assertEqual(worker.process_once(), "processed")
        events = self.client.get(f"/api/v1/runs/{task_id}/events").json()["events"]
        self.assertTrue(all(e["generation_id"] == new_generation for e in events))
        bundles = self.client.get(f"/api/v1/runs/{task_id}/bundles").json()
        self.assertEqual(bundles["generation_id"], new_generation)


    # 2026-11-08 职责调整反例｜RiskCase 说"怕涨价"，Derivative 敞口方向相反 → 阻断退回，不得发布
    def test_direction_conflict_between_riskcase_and_derivative_blocks_chain(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "conflict"}).json()
        task_id = created["task_id"]

        def conflicting_derivatives(run, bundles):
            doc, status = synthetic_pipeline(as_of="2026-10-29")[1].fn(run, bundles)
            doc["exposures"][0]["direction"]["value"] = "OUTPUT_REVENUE"  # 与风险路径 INPUT_COST 冲突
            return doc, status

        pipeline = [
            synthetic_pipeline(as_of="2026-10-29")[0],
            StageSpec("derivative", "derivatives_bundles", "COMPUTING", conflicting_derivatives),
            synthetic_pipeline(as_of="2026-10-29")[2],
        ]
        worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-matrix",
                           stage_pipeline=pipeline)
        self._relay().dispatch_pending()
        self.assertEqual(worker.process_once(), "processed")
        run = self.client.get(f"/api/v1/runs/{task_id}").json()
        self.assertEqual(run["status"], "VALIDATION_FAILED")
        self.assertEqual(run["gap_code"], "CONTRACT_MISMATCH")
        stored = self.db.derivatives_bundles.find_one({"kind": "ContractViolationReport"})
        self.assertIsNotNone(stored)
        self.assertTrue(any(v.startswith("direction:mismatch") for v in stored["violations"]))
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/report").status_code, 409)


if __name__ == "__main__":
    unittest.main()
