"""API tests for the hedge-accounting routes (TestClient, stub client and repo)."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[0]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402
from app.accounting import submit_accounting  # noqa: E402
from test_accounting import StubTransport, case_doc, derivatives_doc  # noqa: E402


class StubAccountingClient:
    def __init__(self, status=200, response=None):
        self.status = status
        self.response = response if response is not None else {"ok": True}
        self.actions = []

    def import_bundle(self, payload):
        return 200, {"bundleId": "HEDGE-1", "batchId": "b1",
                     "relations": [{"relationId": "H-CO-EXP-1"}], "gaps": [], "status": "READY_FOR_REVIEW"}

    def relation_action(self, action, relation_id=None, body=None):
        self.actions.append({"action": action, "relation_id": relation_id, "body": body})
        return self.status, self.response

    def export_bundles(self, relation_ids=None):
        return 200, {"kind": "HedgeAccountingBundle", "relations": []}


class AccountingApiTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, {"TEST_MONGO_URI": "mongodb://127.0.0.1:27018/?replicaSet=rsDev"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.mongo = self._mongo()
        self.db = self.mongo[f"risk_test_{uuid4().hex}"]
        from app.mongo_repository import MongoRunRepository
        self.repo = MongoRunRepository(self.db)
        self.repo.ensure_indexes()
        self.client_stub = StubAccountingClient()
        self.app = TestClient(create_app(repository=self.repo, accounting_client=self.client_stub))
        # A run already at REPORT_READY with an IMPORTED accounting record.
        self.repo.create("演示企业", "req-1", "run-1", "gen-1")
        self.repo.db.runs.update_one({"task_id": "run-1"}, {"$set": {"status": "REPORT_READY",
                                                                     "report_status": "REPORT_READY",
                                                                     "accounting_status": "IMPORTED"}})
        self.repo.db.accounting_bundles.insert_one(
            {"_id": "run-1:gen-1:accounting", "kind": "AccountingImportResult",
             "task_id": "run-1", "generation_id": "gen-1", "input_hash": self.repo.get("run-1").input_hash,
             "accounting_status": "IMPORTED", "relation_ids": ["H-CO-EXP-1"],
             "gaps": [], "warnings": [], "demo_only": False})

    def _mongo(self):
        from pymongo import MongoClient
        return MongoClient(os.environ.get("TEST_MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev"),
                           serverSelectionTimeoutMS=3000)

    def tearDown(self):
        self.mongo.close()

    def test_get_accounting_returns_record(self):
        response = self.app.get("/api/v1/runs/run-1/accounting")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["accounting_status"], "IMPORTED")
        self.assertEqual(body["relation_ids"], ["H-CO-EXP-1"])

    def test_get_accounting_409_when_not_submitted(self):
        self.repo.create("演示企业", "req-2", "run-2", "gen-2")
        response = self.app.get("/api/v1/runs/run-2/accounting")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "ACCOUNTING_NOT_SUBMITTED")

    def test_action_requires_actor(self):
        response = self.app.post("/api/v1/runs/run-1/accounting/relations/H-CO-EXP-1/actions",
                                 json={"action": "approve"})
        self.assertEqual(response.status_code, 422)

    def test_action_forwards_and_records_actor(self):
        response = self.app.post("/api/v1/runs/run-1/accounting/relations/H-CO-EXP-1/actions",
                                 json={"action": "approve", "actor": "复核员甲", "decision": "approved"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client_stub.actions,
                         [{"action": "approve", "relation_id": "H-CO-EXP-1",
                           "body": {"decision": "approved"}}])
        events = list(self.db.events.find({"task_id": "run-1", "status": "ACCOUNTING_ACTION"}))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["actor"], "复核员甲")

    def test_action_rejected_without_import(self):
        self.repo.create("演示企业", "req-3", "run-3", "gen-3")
        response = self.app.post("/api/v1/runs/run-3/accounting/relations/H-1/actions",
                                 json={"action": "test", "actor": "会计员乙"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "ACCOUNTING_NOT_IMPORTED")

    def test_unknown_action_is_422(self):
        response = self.app.post("/api/v1/runs/run-1/accounting/relations/H-1/actions",
                                 json={"action": "destroy", "actor": "x"})
        self.assertEqual(response.status_code, 422)

    def test_resubmit_is_idempotent_when_already_recorded(self):
        response = self.app.post("/api/v1/runs/run-1/accounting/resubmit")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "ACCOUNTING_ALREADY_SUBMITTED")

    def test_resubmit_without_client_is_409(self):
        self.repo.create("演示企业", "req-4", "run-4", "gen-4")
        self.repo.db.runs.update_one({"task_id": "run-4"}, {"$set": {"status": "REPORT_READY",
                                                                     "report_status": "REPORT_READY"}})
        app = TestClient(create_app(repository=self.repo, accounting_client=None))
        # No HEDGE_ACCOUNTING_BASE_URL in the test environment → not configured.
        response = app.post("/api/v1/runs/run-4/accounting/resubmit")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "ACCOUNTING_NOT_CONFIGURED")

    def test_export_forwards_relation_ids(self):
        response = self.app.get("/api/v1/runs/run-1/accounting/export")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["kind"], "HedgeAccountingBundle")


if __name__ == "__main__":
    unittest.main()
