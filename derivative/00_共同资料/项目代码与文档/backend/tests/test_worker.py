import os
import sys
import unittest
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pymongo import MongoClient
from redis import Redis

from app.mongo_repository import MongoRunRepository  # noqa: E402
from app.redis_relay import RedisOutboxRelay  # noqa: E402
from app.worker import RunWorker  # noqa: E402
from app.sources import FixtureSource  # noqa: E402
from app.source_rights import SourceUseDenied  # noqa: E402
from app.snapshot_store import SnapshotRef, SourceSnapshotStore  # noqa: E402
from test_user_risk_evidence import example_payload  # noqa: E402


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mongo = MongoClient(os.environ.get("TEST_MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev"), serverSelectionTimeoutMS=3000)
        cls.mongo.admin.command("ping")
        cls.redis = Redis.from_url(os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6381/0"), decode_responses=True)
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
        self.worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-1")

    def test_no_live_source_moves_task_to_need_more_data(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        self.assertEqual(self.worker.process_once(), "processed")
        self.assertEqual(self.repo.get("run-1").status, "NEED_MORE_DATA")
        self.assertEqual(self.db.events.count_documents({"task_id": "run-1", "status": "NEED_MORE_DATA"}), 1)
        self.assertEqual(self.redis.xpending(self.stream, self.group)["pending"], 0)

    def test_user_path_is_assessed_but_report_stays_blocked(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.repo.submit_user_risk_evidence("run-1", 1, example_payload(), "gen-2")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        self.assertEqual(self.worker.process_once(), "stale")
        self.assertEqual(self.worker.process_once(), "processed")
        run = self.repo.get("run-1")
        gate = self.repo.riskcase_gate("run-1", "gen-2")
        self.assertEqual(run.status, "NEED_MORE_DATA")
        self.assertEqual(run.gap_code, "RISKCASE_REVIEW_PENDING")
        self.assertEqual(run.report_status, "NOT_GENERATED")
        self.assertTrue(gate["eligible"])
        self.assertEqual(gate["commodity_link_status"], "USER_PROVIDED_UNCORROBORATED")

    def test_duplicate_message_does_not_repeat_stage(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        self.assertEqual(self.worker.process_once(), "processed")
        self.redis.xadd(self.stream, {"task_id": "run-1", "generation_id": "gen-1"})
        self.assertEqual(self.worker.process_once(), "duplicate")
        self.assertEqual(self.db.events.count_documents({"task_id": "run-1", "status": "NEED_MORE_DATA"}), 1)

    def test_relay_crash_after_send_before_mark_can_resend_without_duplicate_stage(self):
        run = self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.redis.xadd(self.stream, {"task_id": run.task_id, "generation_id": run.generation_id})
        self.assertEqual(RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending(), 1)
        self.assertEqual(self.worker.process_once(), "processed")
        self.assertEqual(self.worker.process_once(), "duplicate")
        self.assertEqual(self.db.events.count_documents(
            {"task_id": "run-1", "status": "NEED_MORE_DATA"}), 1)

    def test_old_generation_message_cannot_change_current_task(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        self.db.runs.update_one({"task_id": "run-1"}, {"$set": {"generation_id": "gen-2"}})
        self.assertEqual(self.worker.process_once(), "stale")
        self.assertEqual(self.repo.get("run-1").status, "CREATED")

    def test_committed_stage_before_ack_is_recovered_without_duplicate_event(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        self.redis.xreadgroup(self.group, "worker-1", {self.stream: ">"}, count=1)
        self.repo.claim_created("run-1", "gen-1", "worker-1")
        self.repo.finish_need_more_data("run-1", "gen-1", "worker-1")
        recovered = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-2")
        self.assertEqual(recovered.recover_once(min_idle_ms=0), "duplicate")
        self.assertEqual(self.db.events.count_documents({"task_id": "run-1", "status": "NEED_MORE_DATA"}), 1)
        self.assertEqual(self.redis.xpending(self.stream, self.group)["pending"], 0)

    def test_expired_lease_is_reclaimed_and_finished(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        self.redis.xreadgroup(self.group, "worker-1", {self.stream: ">"}, count=1)
        self.repo.claim_created("run-1", "gen-1", "worker-1")
        self.db.runs.update_one({"task_id": "run-1"}, {"$set": {"lease_expires": datetime.now(timezone.utc) - timedelta(seconds=1)}})
        recovered = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-2")
        self.assertEqual(recovered.recover_once(min_idle_ms=0), "processed")
        self.assertEqual(self.repo.get("run-1").status, "NEED_MORE_DATA")
        self.assertEqual(self.redis.xpending(self.stream, self.group)["pending"], 0)

    def test_changed_input_hash_rejects_old_worker_result(self):
        run = self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.assertTrue(self.repo.claim_created("run-1", "gen-1", "worker-1", input_hash=run.input_hash))
        self.db.runs.update_one({"task_id": "run-1"}, {"$set": {"input_hash": "changed"}})
        self.assertFalse(self.repo.finish_need_more_data("run-1", "gen-1", "worker-1", input_hash=run.input_hash))
        self.assertEqual(self.repo.get("run-1").status, "RESEARCHING")
        self.assertEqual(self.db.events.count_documents({"task_id": "run-1", "status": "NEED_MORE_DATA"}), 0)

    def test_old_lease_token_cannot_commit_after_reclaim_by_same_worker_id(self):
        run = self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.assertTrue(self.repo.claim_created("run-1", "gen-1", "worker-1", lease_token="lease-old",
                                                input_hash=run.input_hash))
        self.db.runs.update_one({"task_id": "run-1"}, {"$set": {
            "lease_expires": datetime.now(timezone.utc) - timedelta(seconds=1),
        }})
        self.assertTrue(self.repo.reclaim_expired("run-1", "gen-1", "worker-1", lease_token="lease-new",
                                                  input_hash=run.input_hash))
        self.assertFalse(self.repo.finish_need_more_data("run-1", "gen-1", "worker-1", lease_token="lease-old",
                                                         input_hash=run.input_hash))
        self.assertTrue(self.repo.finish_need_more_data("run-1", "gen-1", "worker-1", lease_token="lease-new",
                                                        input_hash=run.input_hash))

    def test_lease_renewal_extends_current_token_only(self):
        run = self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.repo.claim_created("run-1", "gen-1", "worker-1", lease_token="lease-1", input_hash=run.input_hash)
        self.assertFalse(self.repo.renew_lease("run-1", "gen-1", "worker-1", "wrong", run.input_hash))
        self.assertTrue(self.repo.renew_lease("run-1", "gen-1", "worker-1", "lease-1", run.input_hash))

    def test_lost_stream_replays_expired_research_task_to_new_worker(self):
        run = self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        relay = RedisOutboxRelay(self.repo, self.redis, self.stream, replay_after_seconds=0)
        relay.dispatch_pending()
        self.assertTrue(self.repo.claim_created(run.task_id, run.generation_id, "old-worker",
                                                lease_token="old-token", input_hash=run.input_hash))
        self.db.runs.update_one({"task_id": run.task_id}, {"$set": {
            "lease_expires": datetime.now(timezone.utc) - timedelta(seconds=1),
        }})
        self.redis.delete(self.stream)
        self.assertEqual(relay.dispatch_pending(), 1)
        restarted = RunWorker(self.repo, self.redis, self.stream, self.group, "new-worker")
        self.assertEqual(restarted.process_once(), "processed")
        self.assertEqual(self.repo.get(run.task_id).status, "NEED_MORE_DATA")

    def test_slow_stage_renews_lease_before_commit(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        slow_worker = RunWorker(self.repo, self.redis, self.stream, self.group, "slow-worker",
                                stage_work=lambda _run: time.sleep(1.3), lease_seconds=1,
                                heartbeat_interval_seconds=0.2)
        self.assertEqual(slow_worker.process_once(), "processed")
        self.assertEqual(self.repo.get("run-1").status, "NEED_MORE_DATA")

    def test_demo_source_is_checkpointed_but_cannot_make_real_report(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1", run_mode="demo")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        demo_worker = RunWorker(self.repo, self.redis, self.stream, self.group, "demo-worker",
                                stage_work=lambda run: FixtureSource().load(run.company_name))
        self.assertEqual(demo_worker.process_once(), "processed")
        run = self.repo.get("run-1")
        self.assertEqual(run.status, "NEED_MORE_DATA")
        self.assertEqual(run.gap_code, "DEMO_ONLY_SOURCE")
        self.assertEqual(run.report_status, "NOT_GENERATED")
        checkpoint = self.db.source_checkpoints.find_one({"task_id": "run-1", "generation_id": "gen-1"})
        self.assertEqual(checkpoint["quantity"]["source_type"], "DEMO_ASSUMPTION")
        self.assertTrue(checkpoint["demo_only"])
        gate = self.db.riskcase_gates.find_one({"task_id": "run-1", "generation_id": "gen-1"})
        self.assertFalse(gate["eligible"])
        self.assertIn("DEMO_ASSUMPTION_NOT_EVIDENCE", gate["gap_codes"])

    def test_auto_confirmed_pilot_identity_keeps_demo_fixture_explicit_and_blocked(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1", run_mode="demo")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        demo_worker = RunWorker(self.repo, self.redis, self.stream, self.group, "demo-worker",
                                stage_work=lambda run: FixtureSource().load(run.company_name))
        self.assertEqual(demo_worker.process_once(), "processed")
        run = self.repo.get("run-1")
        self.assertEqual(run.identity_status, "CONFIRMED")
        self.assertEqual(run.gap_code, "DEMO_ONLY_SOURCE")
        gate = self.repo.riskcase_gate("run-1", "gen-1")
        self.assertEqual(gate["identity_status"], "CONFIRMED")
        self.assertFalse(gate["eligible"])

    def test_live_task_rejects_demo_stage_result(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-1",
                           stage_work=lambda run: FixtureSource().load(run.company_name))
        self.assertEqual(worker.process_once(), "processed")
        self.assertEqual(self.repo.get("run-1").gap_code, "DEMO_NOT_REQUESTED")
        self.assertEqual(self.db.source_checkpoints.count_documents({}), 0)

    def test_unexpected_source_error_is_durable_and_does_not_leak_details(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()

        def fail(_run):
            raise RuntimeError("private endpoint and token")

        worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-error",
                           stage_work=fail)
        self.assertEqual(worker.process_once(), "processed")
        run = self.repo.get("run-1")
        self.assertEqual(run.status, "SYSTEM_ERROR")
        self.assertEqual(run.gap_code, "SOURCE_STAGE_ERROR")
        self.assertEqual(self.redis.xpending(self.stream, self.group)["pending"], 0)
        self.assertNotIn("private", str(self.repo.events("run-1", "gen-1")))

    def test_source_permission_denial_is_explained_as_missing_authorization(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()

        def denied(_run):
            raise SourceUseDenied("S7: AUTOMATED_FETCH is UNKNOWN")

        worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-denied",
                           stage_work=denied)
        self.assertEqual(worker.process_once(), "processed")
        self.assertEqual(self.repo.get("run-1").status, "NEED_MORE_DATA")
        self.assertEqual(self.repo.get("run-1").gap_code, "SOURCE_USE_NOT_AUTHORIZED")

    def test_demo_checkpoint_file_hash_matches_mongo_reference(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1", run_mode="demo")
        RedisOutboxRelay(self.repo, self.redis, self.stream).dispatch_pending()
        root = Path(__file__).resolve().parents[2] / "runtime" / "source-snapshot-tests"
        store = SourceSnapshotStore(root)
        worker = RunWorker(self.repo, self.redis, self.stream, self.group, "demo-snapshot-worker",
                           stage_work=lambda run: FixtureSource().load(run.company_name),
                           snapshot_store=store)
        self.assertEqual(worker.process_once(), "processed")
        checkpoint = self.db.source_checkpoints.find_one({"task_id": "run-1", "generation_id": "gen-1"})
        ref = SnapshotRef(**checkpoint["snapshot_ref"])
        self.addCleanup((Path(__file__).resolve().parents[2] / ref.relative_path).unlink, missing_ok=True)
        self.assertTrue(store.verify(ref))
        self.assertEqual(checkpoint["input_hash"], self.repo.get("run-1").input_hash)
        self.assertEqual(store.audit([ref]).missing, ())


if __name__ == "__main__":
    unittest.main()
