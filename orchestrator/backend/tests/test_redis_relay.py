import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pymongo import MongoClient
from redis import Redis

from app.mongo_repository import MongoRunRepository  # noqa: E402
from app.redis_relay import RedisOutboxRelay  # noqa: E402


class RedisRelayTests(unittest.TestCase):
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

    def test_relay_sends_pending_intent_and_marks_it_delivered(self):
        repo = MongoRunRepository(self.mongo[f"risk_test_{uuid4().hex}"])
        repo.ensure_indexes()
        run = repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        stream = f"risk-test-{uuid4().hex}"
        relay = RedisOutboxRelay(repo, self.redis, stream)
        self.assertEqual(relay.dispatch_pending(), 1)
        messages = self.redis.xrange(stream)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0][1], {"task_id": run.task_id, "generation_id": run.generation_id})
        self.assertEqual(repo.pending_intents(), [])
        self.assertEqual(relay.dispatch_pending(), 0)

    def test_lost_stream_is_replayed_from_mongo(self):
        repo = MongoRunRepository(self.mongo[f"risk_test_{uuid4().hex}"])
        repo.ensure_indexes()
        repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        stream = f"risk-test-{uuid4().hex}"
        relay = RedisOutboxRelay(repo, self.redis, stream, replay_after_seconds=0)
        self.assertEqual(relay.dispatch_pending(), 1)
        self.redis.delete(stream)
        self.assertEqual(relay.dispatch_pending(), 1)
        self.assertEqual(len(self.redis.xrange(stream)), 1)

    def test_finished_run_is_not_replayed(self):
        repo = MongoRunRepository(self.mongo[f"risk_test_{uuid4().hex}"])
        repo.ensure_indexes()
        repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        stream = f"risk-test-{uuid4().hex}"
        relay = RedisOutboxRelay(repo, self.redis, stream, replay_after_seconds=0)
        relay.dispatch_pending()
        self.redis.delete(stream)
        self.assertTrue(repo.claim_created("run-1", "gen-1", "worker-1"))
        self.assertTrue(repo.finish_need_more_data("run-1", "gen-1", "worker-1"))
        self.assertEqual(relay.dispatch_pending(), 0)

    def test_stream_is_trimmed_to_maxlen(self):
        repo = MongoRunRepository(self.mongo[f"risk_test_{uuid4().hex}"])
        repo.ensure_indexes()
        runs = [repo.create("湖南裕能", f"req-{i}", f"run-{i}", f"gen-{i}") for i in range(3)]
        stream = f"risk-test-{uuid4().hex}"
        relay = RedisOutboxRelay(repo, self.redis, stream, stream_maxlen=2)
        self.assertEqual(relay.dispatch_pending(), 3)
        messages = self.redis.xrange(stream)
        self.assertEqual(len(messages), 2)
        # 最旧的被裁掉，只剩最新两条
        self.assertEqual(messages[-1][1], {"task_id": runs[-1].task_id, "generation_id": runs[-1].generation_id})
        self.assertEqual(messages[0][1], {"task_id": runs[1].task_id, "generation_id": runs[1].generation_id})

    def test_expired_lease_is_replayed_after_stream_loss(self):
        repo = MongoRunRepository(self.mongo[f"risk_test_{uuid4().hex}"])
        repo.ensure_indexes()
        repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        stream = f"risk-test-{uuid4().hex}"
        relay = RedisOutboxRelay(repo, self.redis, stream, replay_after_seconds=0)
        relay.dispatch_pending()
        self.redis.delete(stream)
        self.assertTrue(repo.claim_created("run-1", "gen-1", "worker-1"))
        repo.db.runs.update_one({"task_id": "run-1"}, {"$set": {
            "lease_expires": datetime.now(timezone.utc) - timedelta(seconds=1),
        }})
        self.assertEqual(relay.dispatch_pending(), 1)
        self.assertEqual(len(self.redis.xrange(stream)), 1)


if __name__ == "__main__":
    unittest.main()
