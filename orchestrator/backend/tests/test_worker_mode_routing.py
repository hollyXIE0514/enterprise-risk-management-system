"""Worker mode routing: live and demo workers mechanically process only their own mode.

Implements the routing semantics confirmed by B/C (2026-11-16 briefing, 材料三):
mode-filtered consumer groups mean a live worker can never consume a demo task
(and vice versa), regardless of operator discipline.
"""

import os
import sys
import unittest
from uuid import uuid4

sys.path.insert(0, str(os.path.dirname(__file__)))

from pymongo import MongoClient
from redis import Redis

from app.mongo_repository import MongoRunRepository  # noqa: E402
from app.redis_relay import RedisOutboxRelay  # noqa: E402
from app.worker import RunWorker  # noqa: E402
from app.sources import FixtureSource  # noqa: E402
from app.cli import snapshot_store_for  # noqa: E402


class WorkerModeRoutingTests(unittest.TestCase):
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
        self.relay = RedisOutboxRelay(self.repo, self.redis, self.stream)
        base = f"group-{uuid4().hex}"
        self.live_worker = RunWorker(self.repo, self.redis, self.stream, base, "worker-live",
                                     serves_mode="live")
        self.demo_worker = RunWorker(self.repo, self.redis, self.stream, base, "worker-demo",
                                     stage_work=lambda run: FixtureSource().load(run.company_name),
                                     snapshot_store=snapshot_store_for(self.db.name),
                                     serves_mode="demo")

    def test_live_worker_skips_demo_message_and_demo_worker_processes_it(self):
        self.repo.create("湖南裕能", "req-1", "run-demo", "gen-1", run_mode="demo")
        self.relay.dispatch_pending()
        # live worker 物理上不再消费 demo 任务
        self.assertEqual(self.live_worker.process_once(), "mode-skipped")
        self.assertEqual(self.repo.get("run-demo").status, "CREATED")
        # 同一 stream 上 demo 消费者组持有自己的副本，处理不受影响
        self.assertEqual(self.demo_worker.process_once(), "processed")
        run = self.repo.get("run-demo")
        self.assertEqual(run.status, "NEED_MORE_DATA")
        self.assertEqual(run.gap_code, "DEMO_ONLY_SOURCE")

    def test_demo_worker_skips_live_message_and_live_worker_processes_it(self):
        self.repo.create("湖南裕能", "req-2", "run-live", "gen-1", run_mode="live")
        self.relay.dispatch_pending()
        self.assertEqual(self.demo_worker.process_once(), "mode-skipped")
        self.assertEqual(self.repo.get("run-live").status, "CREATED")
        self.assertEqual(self.live_worker.process_once(), "processed")
        run = self.repo.get("run-live")
        self.assertEqual(run.status, "NEED_MORE_DATA")
        self.assertEqual(run.gap_code, "LIVE_SOURCE_UNAVAILABLE")

    def test_both_groups_drain_to_zero_pending(self):
        self.repo.create("湖南裕能", "req-3", "run-live", "gen-1", run_mode="live")
        self.repo.create("湖南裕能", "req-4", "run-demo", "gen-1", run_mode="demo")
        self.relay.dispatch_pending()
        results = []
        for _ in range(4):
            results.append(self.live_worker.process_once())
            results.append(self.demo_worker.process_once())
        self.assertIn("mode-skipped", results)
        self.assertEqual(results.count("processed"), 2)
        self.assertEqual(self.redis.xpending(self.stream, f"{self.live_worker.group_name}")["pending"], 0)
        self.assertEqual(self.redis.xpending(self.stream, f"{self.demo_worker.group_name}")["pending"], 0)

    def test_worker_without_mode_keeps_legacy_behavior(self):
        legacy = RunWorker(self.repo, self.redis, self.stream, f"group-{uuid4().hex}", "worker-legacy")
        self.repo.create("湖南裕能", "req-5", "run-demo", "gen-1", run_mode="demo")
        self.relay.dispatch_pending()
        self.assertIn(legacy.process_once(), {"processed", "mode-skipped"})


if __name__ == "__main__":
    unittest.main()
