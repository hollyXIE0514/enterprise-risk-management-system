import os
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from pymongo import MongoClient
from redis import Redis

from app.main import create_app
from app.mongo_repository import MongoRunRepository


class HealthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mongo = MongoClient(os.environ.get("TEST_MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev"), serverSelectionTimeoutMS=3000)
        cls.redis = Redis.from_url(os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6381/0"), decode_responses=True)

    @classmethod
    def tearDownClass(cls):
        cls.mongo.close()
        cls.redis.close()

    def test_readiness_checks_replica_set_and_redis(self):
        repo = MongoRunRepository(self.mongo[f"risk_test_{uuid4().hex}"])
        response = TestClient(create_app(repo, self.redis)).get("/api/v1/health/ready")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ready")

    def test_readiness_fails_when_redis_is_unavailable(self):
        repo = MongoRunRepository(self.mongo[f"risk_test_{uuid4().hex}"])
        broken_redis = Redis.from_url("redis://127.0.0.1:6399/0", socket_connect_timeout=0.2)
        try:
            response = TestClient(create_app(repo, broken_redis)).get("/api/v1/health/ready")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["redis"], "unavailable")
        finally:
            broken_redis.close()


if __name__ == "__main__":
    unittest.main()
