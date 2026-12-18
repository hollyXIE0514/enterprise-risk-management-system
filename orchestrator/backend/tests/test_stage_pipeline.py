"""D2 integration tests: the three-stage pipeline on real MongoDB and Redis.

SYNTHETIC bundles from the frozen contract examples drive the pipeline; they
carry SYNTHETIC markers and never reach the CLI or demo/live paths. What is
under test is the base platform: atomic persistence, generation guard,
duplicate delivery, contract-mismatch attribution and explainable gaps.
"""

import os
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pymongo import MongoClient
from redis import Redis

from app.mongo_repository import MongoRunRepository  # noqa: E402
from app.redis_relay import RedisOutboxRelay  # noqa: E402
from app.worker import RunWorker  # noqa: E402
from app.stage_pipeline import StageSuspended, StageSpec  # noqa: E402
from app.synthetic_pipeline import synthetic_pipeline, suspended_case_stage  # noqa: E402
from test_user_risk_evidence import example_payload  # noqa: E402


class StagePipelineTests(unittest.TestCase):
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
        self.relay = RedisOutboxRelay(self.repo, self.redis, self.stream)
        self.worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-1",
                                stage_pipeline=synthetic_pipeline(as_of="2026-10-29"))

    def dispatch_and_process(self):
        self.relay.dispatch_pending()
        return self.worker.process_once()

    def test_full_chain_reaches_report_ready_with_three_bundles(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.assertEqual(self.dispatch_and_process(), "processed")
        run = self.repo.get("run-1")
        self.assertEqual(run.status, "REPORT_READY")
        self.assertEqual(run.report_status, "REPORT_READY")

        case = self.repo.stage_bundle("case_analysis_bundles", "run-1", "gen-1")
        derivatives = self.repo.stage_bundle("derivatives_bundles", "run-1", "gen-1")
        report = self.repo.stage_bundle("deriv_report_results", "run-1", "gen-1")
        self.assertEqual(case["outcome"], "SUCCESS")
        self.assertEqual(derivatives["case_bundle_id"], case["bundle_id"])
        self.assertEqual(report["case_bundle_id"], case["bundle_id"])
        self.assertEqual(report["derivatives_bundle_id"], derivatives["bundle_id"])
        # Envelope adaptation: the synthetic bundle now belongs to this run.
        self.assertEqual(case["task_id"], "run-1")
        self.assertEqual(case["generation_id"], "gen-1")
        self.assertEqual(case["company_id"], run.company_id)
        self.assertEqual(case["input_hash"], run.input_hash)

        statuses = [e["status"] for e in self.db.events.find({"task_id": "run-1", "generation_id": "gen-1"})]
        self.assertEqual(statuses, ["CREATED", "RESEARCHING", "ANALYZING", "COMPUTING",
                                    "REPORT_VERIFYING", "REPORT_READY"])
        self.assertEqual(self.redis.xpending(self.stream, self.group)["pending"], 0)

    def test_duplicate_delivery_publishes_one_chain_only(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.relay.dispatch_pending()
        self.assertEqual(self.worker.process_once(), "processed")
        # Same message redelivered (crash between write and ack).
        self.redis.xadd(self.stream, {"task_id": "run-1", "generation_id": "gen-1"})
        self.assertEqual(self.worker.process_once(), "duplicate")
        self.assertEqual(self.db.case_analysis_bundles.count_documents(
            {"task_id": "run-1", "kind": "CaseAnalysisBundle"}), 1)
        self.assertEqual(self.db.derivatives_bundles.count_documents(
            {"task_id": "run-1", "kind": "DerivativesBundle"}), 1)
        self.assertEqual(self.db.deriv_report_results.count_documents(
            {"task_id": "run-1", "kind": "DerivReportResult"}), 1)
        self.assertEqual(self.db.events.count_documents({"task_id": "run-1", "status": "REPORT_READY"}), 1)

    def test_old_worker_token_cannot_write_after_new_generation(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.assertEqual(self.dispatch_and_process(), "processed")
        # Input correction creates a new generation; the old generation's
        # submit must fail on every repository path.
        run = self.repo.get("run-1")
        self.repo.submit_user_risk_evidence("run-1", 1, example_payload(), "gen-2")
        new_run = self.repo.get("run-1")
        self.assertNotEqual(new_run.generation_id, run.generation_id)
        stale = self.repo.submit_stage_bundle(
            "run-1", run.generation_id, "worker-1", "stale-token", run.input_hash,
            "REPORT_VERIFYING", "REPORT_READY", terminal=True,
        )
        self.assertFalse(stale)
        self.assertIsNone(self.repo.stage_bundle("case_analysis_bundles", "run-1", "gen-2"))

    def test_contract_mismatch_is_attributed_and_explained(self):
        # A derivatives bundle that names a commodity absent from the case
        # bundle must be rejected before persistence, with the rule recorded.
        def bad_derivatives(run, bundles):
            doc, status = synthetic_pipeline(as_of="2026-10-29")[1].fn(run, bundles)
            doc["exposures"][0]["commodity_role"]["value"] = "未申报商品X"
            return doc, status

        pipeline = [
            synthetic_pipeline(as_of="2026-10-29")[0],
            StageSpec("derivative", "derivatives_bundles", "COMPUTING", bad_derivatives),
            synthetic_pipeline(as_of="2026-10-29")[2],
        ]
        worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-1",
                           stage_pipeline=pipeline)
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.relay.dispatch_pending()
        self.assertEqual(worker.process_once(), "processed")
        run = self.repo.get("run-1")
        self.assertEqual(run.status, "VALIDATION_FAILED")
        self.assertEqual(run.gap_code, "CONTRACT_MISMATCH")
        self.assertEqual(run.report_status, "REPORT_BLOCKED")
        # The invalid bundle must not be persisted as a bundle.
        self.assertEqual(self.db.derivatives_bundles.count_documents(
            {"task_id": "run-1", "kind": "DerivativesBundle"}), 0)
        stored = self.db.derivatives_bundles.find_one({"kind": "ContractViolationReport"})
        self.assertIsNotNone(stored)
        self.assertTrue(any(v.startswith("commodity:unknown") for v in stored["violations"]))
        self.assertIsNone(self.repo.stage_bundle("deriv_report_results", "run-1", "gen-1"))

    def test_non_success_case_bundle_stops_chain_with_explainable_gap(self):
        pipeline = [
            StageSpec("riskcase", "case_analysis_bundles", "ANALYZING",
                      suspended_case_stage("SOURCE_PERMISSION_UNKNOWN", as_of="2026-10-29")),
            synthetic_pipeline(as_of="2026-10-29")[1],
            synthetic_pipeline(as_of="2026-10-29")[2],
        ]
        worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-1",
                           stage_pipeline=pipeline)
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.relay.dispatch_pending()
        self.assertEqual(worker.process_once(), "processed")
        run = self.repo.get("run-1")
        self.assertEqual(run.status, "NEED_MORE_DATA")
        self.assertEqual(run.gap_code, "SOURCE_PERMISSION_UNKNOWN")
        stored = self.repo.stage_bundle("case_analysis_bundles", "run-1", "gen-1")
        self.assertEqual(stored["outcome"], "SOURCE_PERMISSION_UNKNOWN")
        self.assertEqual(stored["recorded_as_gap"], "SOURCE_PERMISSION_UNKNOWN")
        # Downstream bundles must not exist.
        self.assertIsNone(self.repo.stage_bundle("derivatives_bundles", "run-1", "gen-1"))
        self.assertIsNone(self.repo.stage_bundle("deriv_report_results", "run-1", "gen-1"))

    def test_worker_without_pipeline_keeps_d1_behavior(self):
        worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-1")
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.relay.dispatch_pending()
        self.assertEqual(worker.process_once(), "processed")
        run = self.repo.get("run-1")
        self.assertEqual(run.status, "NEED_MORE_DATA")
        self.assertEqual(run.gap_code, "LIVE_SOURCE_UNAVAILABLE")
        self.assertIsNone(self.repo.stage_bundle("case_analysis_bundles", "run-1", "gen-1"))


if __name__ == "__main__":
    unittest.main()
