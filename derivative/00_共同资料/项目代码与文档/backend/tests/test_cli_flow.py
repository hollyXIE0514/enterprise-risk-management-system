import os
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pymongo import MongoClient

from app.cli import audit_snapshots, relay_once, worker_once  # noqa: E402
from app.mongo_repository import MongoRunRepository  # noqa: E402
from app.snapshot_store import SnapshotRef, SourceSnapshotStore  # noqa: E402


class CliFlowTests(unittest.TestCase):
    def test_separate_relay_and_worker_steps_advance_created_run(self):
        mongo_uri = os.environ.get("TEST_MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev")
        redis_url = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6381/0")
        database = f"risk_test_{uuid4().hex}"
        stream = f"risk-test-{uuid4().hex}"
        group = f"group-{uuid4().hex}"
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)
        try:
            repo = MongoRunRepository(client[database])
            repo.ensure_indexes()
            repo.create("湖南裕能", "req-1", "run-1", "gen-1")
            self.assertEqual(relay_once(mongo_uri, database, redis_url, stream), 1)
            self.assertEqual(worker_once(mongo_uri, database, redis_url, stream, group, "worker-1"), "processed")
            self.assertEqual(repo.get("run-1").status, "NEED_MORE_DATA")
        finally:
            client.close()

    def test_explicit_demo_worker_keeps_fixture_labeled_and_report_closed(self):
        mongo_uri = os.environ.get("TEST_MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev")
        redis_url = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6381/0")
        database = f"risk_test_{uuid4().hex}"
        stream = f"risk-test-{uuid4().hex}"
        group = f"group-{uuid4().hex}"
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)
        try:
            repo = MongoRunRepository(client[database])
            repo.ensure_indexes()
            repo.create("湖南裕能", "req-1", "run-1", "gen-1", run_mode="demo")
            relay_once(mongo_uri, database, redis_url, stream)
            self.assertEqual(worker_once(mongo_uri, database, redis_url, stream, group, "worker-1",
                                         demo_fixture=True), "processed")
            self.assertEqual(repo.get("run-1").gap_code, "DEMO_ONLY_SOURCE")
            self.assertEqual(repo.get("run-1").report_status, "NOT_GENERATED")
            self.assertEqual(client[database].source_checkpoints.count_documents({"demo_only": True}), 1)
            checkpoint = client[database].source_checkpoints.find_one({"task_id": "run-1"})
            ref = SnapshotRef(**checkpoint["snapshot_ref"])
            self.assertIn(database, ref.relative_path)
            store = SourceSnapshotStore(Path(__file__).resolve().parents[2] /
                                        "runtime" / "source-snapshots" / database)
            self.assertTrue(store.verify(ref))
            preview = repo.demo_report_preview("run-1")
            self.assertEqual(len(preview["chapters"]), 12)
            self.assertEqual(preview["validation"]["status"], "PASS")
            self.assertEqual(preview["generation_id"], "gen-1")
            self.assertEqual(repo.get("run-1").report_status, "NOT_GENERATED")
            self.addCleanup((Path(__file__).resolve().parents[2] / ref.relative_path).unlink,
                            missing_ok=True)
            (Path(__file__).resolve().parents[2] / ref.relative_path).unlink()
            self.assertIn(ref.relative_path, audit_snapshots(mongo_uri, database)["missing"])
        finally:
            client.close()


if __name__ == "__main__":
    unittest.main()
