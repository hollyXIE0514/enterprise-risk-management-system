"""Integration tests: hedge-accounting submission after REPORT_READY on real MongoDB/Redis.

The three-stage synthetic pipeline drives a run to REPORT_READY; the
accounting submission runs after the terminal commit and must never change
that terminal state. Bundle enrichment (quantity split, contract terms) is
DEMO_ASSUMPTION-marked synthetic data standing in for the future Derivative
patch; it exercises the same payload path the real bundles will take.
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
from app.synthetic_pipeline import derivatives_stage, synthetic_pipeline  # noqa: E402
from app.accounting import submit_accounting  # noqa: E402


class StubAccounting:
    def __init__(self, fail=False, duplicate=False):
        self.calls = []
        self.fail = fail
        self.duplicate = duplicate

    def import_bundle(self, payload):
        self.calls.append(payload)
        if self.fail:
            raise ConnectionError("accounting service down")
        if self.duplicate:
            return 400, {"error": "敞口已导入"}
        return 200, {"bundleId": f"HEDGE-{payload['taskId']}", "batchId": "batch-1",
                     "status": "READY_FOR_REVIEW",
                     "relations": [{"relationId": "H-CO-EXP-1", "exposureId": "EXP-1",
                                    "eligibleQuantity": "40", "ratio": "1.0"}],
                     "gaps": []}


def enriched_derivatives(as_of=None):
    """Synthetic derivatives stage with the accounting-required quantity split.

    Standing in for the Derivative patch; every added number is DEMO_ASSUMPTION.
    """
    base_fn = derivatives_stage(as_of)

    def fn(run, bundles):
        doc, _ = base_fn(run, bundles)
        for exposure in doc.get("exposures", []):
            exposure["quantity"] = {"value": 100, "unit": "吨"}
            exposure["locked_quantity"] = {"value": 60, "unit": "吨/月",
                                           "source_type": "DEMO_ASSUMPTION"}
            exposure["open_quantity"] = {"value": 40, "unit": "吨/月",
                                         "source_type": "DEMO_ASSUMPTION"}
            exposure["hedge_existing"] = {"value": 0, "unit": "吨"}
            exposure["unreconciled_quantity"] = {"value": 0, "unit": "吨"}
        for index, proposal in enumerate(doc.get("proposals", [])):
            proposal["contract_terms"] = {
                "contract_id": proposal.get("contract_id") or f"FUT-{index:03d}",
                "notional": 4000000, "currency": "CNY",
                "start": "2026-12-01", "end": "2027-06-01",
                "counterparty": "演示期货公司", "credit_rating": "AA",
                "source_type": "DEMO_ASSUMPTION",
            }
        return doc, "COMPUTING"

    return fn


class AccountingIntegrationTests(unittest.TestCase):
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

    def _run_pipeline(self, stub, enriched=True):
        stages = synthetic_pipeline(as_of="2026-10-29")
        if enriched:
            stages[1] = type(stages[1])("derivative", "derivatives_bundles", "COMPUTING",
                                        enriched_derivatives(as_of="2026-10-29"))
        stub_client = StubAccounting() if stub is None else stub
        submitter = (lambda run, produced: submit_accounting(self.repo, stub_client, run, produced))
        worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-1",
                           stage_pipeline=stages, accounting_submitter=submitter)
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.relay = RedisOutboxRelay(self.repo, self.redis, self.stream)
        self.relay.dispatch_pending()
        self.assertEqual(worker.process_once(), "processed")
        return stub_client

    def test_report_ready_then_accounting_imported(self):
        stub = self._run_pipeline(StubAccounting())
        self.assertEqual(len(stub.calls), 1)
        run = self.repo.get("run-1")
        self.assertEqual(run.status, "REPORT_READY")
        self.assertEqual(run.report_status, "REPORT_READY")
        self.assertEqual(run.accounting_status, "IMPORTED")
        record = self.repo.accounting_result("run-1", "gen-1")
        self.assertEqual(record["accounting_status"], "IMPORTED")
        self.assertEqual(record["relation_ids"], ["H-CO-EXP-1"])
        self.assertEqual(record["accounting_bundle_id"], "HEDGE-run-1")
        self.assertFalse(record["demo_only"])
        statuses = [e["status"] for e in self.db.events.find({"task_id": "run-1", "generation_id": "gen-1"})]
        self.assertEqual(statuses, ["CREATED", "RESEARCHING", "ANALYZING", "COMPUTING",
                                    "REPORT_VERIFYING", "REPORT_READY", "ACCOUNTING_IMPORTED"])
        # Report body untouched by the downstream stage.
        report = self.repo.stage_bundle("deriv_report_results", "run-1", "gen-1")
        self.assertEqual(report["report_status"], "REPORT_READY")

    def test_plain_v1_bundles_block_input_without_calling_service(self):
        stub = self._run_pipeline(StubAccounting(), enriched=False)
        self.assertEqual(stub.calls, [])
        run = self.repo.get("run-1")
        self.assertEqual(run.status, "REPORT_READY")
        self.assertEqual(run.accounting_status, "INPUT_BLOCKED")
        record = self.repo.accounting_result("run-1", "gen-1")
        paths = {item["path"] for item in record["gaps"]}
        self.assertIn("derivatives.exposures[0].open_quantity", paths)
        self.assertIn("derivatives.proposals[0].contract_terms", paths)

    def test_service_failure_keeps_report_terminal_state(self):
        self._run_pipeline(StubAccounting(fail=True))
        run = self.repo.get("run-1")
        self.assertEqual(run.status, "REPORT_READY")
        self.assertEqual(run.report_status, "REPORT_READY")
        self.assertEqual(run.accounting_status, "SERVICE_UNAVAILABLE")
        record = self.repo.accounting_result("run-1", "gen-1")
        self.assertEqual(record["gaps"][0]["issue"], "SERVICE_UNREACHABLE")

    def test_duplicate_rejection_is_normalized_to_imported(self):
        self._run_pipeline(StubAccounting(duplicate=True))
        run = self.repo.get("run-1")
        self.assertEqual(run.accounting_status, "IMPORTED")
        record = self.repo.accounting_result("run-1", "gen-1")
        self.assertIn("DUPLICATE_REJECTED_BY_SERVER", [item["issue"] for item in record["warnings"]])

    def test_resubmission_is_idempotent(self):
        stub = self._run_pipeline(StubAccounting())
        run = self.repo.get("run-1")
        produced = {"CaseAnalysisBundle": self.repo.stage_bundle("case_analysis_bundles", "run-1", "gen-1"),
                    "DerivativesBundle": self.repo.stage_bundle("derivatives_bundles", "run-1", "gen-1")}
        self.assertIsNone(submit_accounting(self.repo, stub, run, produced))
        self.assertEqual(self.db.accounting_bundles.count_documents({"task_id": "run-1"}), 1)
        self.assertEqual(len(stub.calls), 1)

    def test_without_submitter_accounting_stays_not_submitted(self):
        stages = synthetic_pipeline(as_of="2026-10-29")
        worker = RunWorker(self.repo, self.redis, self.stream, self.group, "worker-1",
                           stage_pipeline=stages)
        self.repo.create("湖南裕能", "req-1", "run-2", "gen-2")
        self.relay = RedisOutboxRelay(self.repo, self.redis, self.stream)
        self.relay.dispatch_pending()
        self.assertEqual(worker.process_once(), "processed")
        run = self.repo.get("run-2")
        self.assertEqual(run.status, "REPORT_READY")
        self.assertEqual(run.accounting_status, "NOT_SUBMITTED")
        self.assertIsNone(self.repo.accounting_result("run-2", "gen-2"))


if __name__ == "__main__":
    unittest.main()
