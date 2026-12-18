"""Four-agent assembly tests: gate pipeline, persistence, dispatch (real MongoDB)."""

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pymongo import MongoClient  # noqa: E402

from app.assembly import (AssemblyError, AssemblyPipeline, DerivReportClient,  # noqa: E402
                          load_json_bundle, validate_pair)
from app.mongo_repository import MongoRunRepository  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "docs/d0/examples"


def load_example(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def adapted_pair(task_id: str, generation_id: str) -> tuple[dict, dict]:
    case = load_example("qualitative-case-bundle.json")
    derivatives = load_example("derivatives-bundle.synthetic.json")
    for doc in (case, derivatives):
        doc["task_id"] = task_id
        doc["generation_id"] = generation_id
    return case, derivatives


class StubDerivReport:
    def __init__(self, status=201, response=None):
        self.status = status
        self.response = response if response is not None else {"task_id": "DR-1", "state": "QUEUED"}
        self.calls = []

    def submit_task(self, task_id, case_bundle_path, derivative_bundle_path):
        self.calls.append((task_id, case_bundle_path, derivative_bundle_path))
        return self.status, self.response

    def get_task(self, task_ref):
        return 200, {"task_id": task_ref, "state": "DONE"}


class LoadAndValidateTests(unittest.TestCase):
    def test_missing_file_raises_structured_error(self):
        with self.assertRaises(AssemblyError) as ctx:
            load_json_bundle("/nonexistent/case.json", "CaseAnalysisBundle")
        self.assertEqual(ctx.exception.code, "BUNDLE_FILE_MISSING")

    def test_wrong_kind_is_rejected(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump({"kind": "SomethingElse"}, fh)
            path = fh.name
        try:
            with self.assertRaises(AssemblyError) as ctx:
                load_json_bundle(path, "CaseAnalysisBundle")
            self.assertEqual(ctx.exception.code, "BUNDLE_KIND_MISMATCH")
        finally:
            os.unlink(path)

    def test_incomplete_envelope_is_rejected(self):
        doc = load_example("qualitative-case-bundle.json")
        doc.pop("input_hash")
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False)
            path = fh.name
        try:
            with self.assertRaises(AssemblyError) as ctx:
                load_json_bundle(path, "CaseAnalysisBundle")
            self.assertEqual(ctx.exception.code, "BUNDLE_ENVELOPE_INCOMPLETE")
        finally:
            os.unlink(path)

    def test_clean_pair_has_no_violations(self):
        case, derivatives = adapted_pair("run-x", "gen-x")
        self.assertEqual(validate_pair(case, derivatives), [])

    def test_direction_mismatch_is_detected(self):
        case, derivatives = adapted_pair("run-x", "gen-x")
        derivatives["exposures"][0]["direction"]["value"] = "OUTPUT_REVENUE"
        self.assertIn("direction:mismatch", validate_pair(case, derivatives))


class AssemblyPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mongo = MongoClient(os.environ.get("TEST_MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev"),
                                serverSelectionTimeoutMS=3000)
        cls.mongo.admin.command("ping")

    @classmethod
    def tearDownClass(cls):
        cls.mongo.close()

    def setUp(self):
        self.db = self.mongo[f"risk_test_{uuid4().hex}"]
        self.repo = MongoRunRepository(self.db)
        self.repo.ensure_indexes()
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.run = self.repo.get("run-1")
        self.paths = {}
        for name, doc in (("case", adapted_pair(self.run.task_id, self.run.generation_id)[0]),
                          ("deriv", adapted_pair(self.run.task_id, self.run.generation_id)[1])):
            fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
            json.dump(doc, fh, ensure_ascii=False)
            fh.close()
            self.paths[name] = fh.name
        self.addCleanup(lambda: [os.unlink(p) for p in self.paths.values()])

    def test_happy_path_persists_and_dispatches(self):
        stub = StubDerivReport()
        pipeline = AssemblyPipeline(self.repo, stub)
        record = pipeline.submit(self.run, self.paths["case"], self.paths["deriv"])
        self.assertEqual(record["derivreport_status"], 201)
        self.assertEqual(stub.calls, [(self.run.task_id, self.paths["case"], self.paths["deriv"])])
        persisted = self.repo.stage_bundle("case_analysis_bundles", "run-1", "gen-1")
        self.assertEqual(persisted["delivered_via"], "assembly")
        self.assertIsNotNone(self.repo.stage_bundle("derivatives_bundles", "run-1", "gen-1"))
        statuses = [e["status"] for e in self.db.events.find({"task_id": "run-1"})]
        self.assertIn("ASSEMBLY_INGESTED", statuses)
        self.assertIn("ASSEMBLY_DISPATCHED", statuses)
        run_doc = self.db.runs.find_one({"task_id": "run-1"})
        self.assertEqual(run_doc["assembly_dispatch"]["http_status"], 201)

    def test_resubmission_redispatches_idempotently(self):
        # C 侧现已幂等（重复导入返回已有关系），故允许补派发：不重复落库、不重复建账。
        stub = StubDerivReport()
        pipeline = AssemblyPipeline(self.repo, stub)
        pipeline.submit(self.run, self.paths["case"], self.paths["deriv"])
        record = pipeline.submit(self.run, self.paths["case"], self.paths["deriv"])
        self.assertEqual(record["derivreport_status"], 201)
        self.assertEqual(self.db.accounting_bundles.count_documents({}), 0)
        self.assertEqual(self.db.case_analysis_bundles.count_documents({"task_id": "run-1"}), 1)

    def test_contract_violation_blocks_dispatch(self):
        case, derivatives = adapted_pair(self.run.task_id, self.run.generation_id)
        derivatives["exposures"][0]["direction"]["value"] = "OUTPUT_REVENUE"
        fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(derivatives, fh, ensure_ascii=False)
        fh.close()
        self.addCleanup(lambda: os.unlink(fh.name))
        stub = StubDerivReport()
        pipeline = AssemblyPipeline(self.repo, stub)
        with self.assertRaises(AssemblyError) as ctx:
            pipeline.submit(self.run, self.paths["case"], fh.name)
        self.assertEqual(ctx.exception.code, "CONTRACT_VIOLATIONS")
        self.assertIn("direction:mismatch", ctx.exception.detail)
        self.assertEqual(stub.calls, [])
        self.assertIsNone(self.repo.stage_bundle("case_analysis_bundles", "run-1", "gen-1"))

    def test_schema_version_gate(self):
        case, derivatives = adapted_pair(self.run.task_id, self.run.generation_id)
        case["schema_version"] = "2.0"
        fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(case, fh, ensure_ascii=False)
        fh.close()
        self.addCleanup(lambda: os.unlink(fh.name))
        pipeline = AssemblyPipeline(self.repo, StubDerivReport())
        with self.assertRaises(AssemblyError) as ctx:
            pipeline.submit(self.run, fh.name, self.paths["deriv"])
        self.assertEqual(ctx.exception.code, "BUNDLE_SCHEMA_VERSION")

    def test_generation_mismatch_gate(self):
        case, _ = adapted_pair(self.run.task_id, "gen-other")
        fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(case, fh, ensure_ascii=False)
        fh.close()
        self.addCleanup(lambda: os.unlink(fh.name))
        pipeline = AssemblyPipeline(self.repo, StubDerivReport())
        with self.assertRaises(AssemblyError) as ctx:
            pipeline.submit(self.run, fh.name, self.paths["deriv"])
        self.assertEqual(ctx.exception.code, "BUNDLE_GENERATION_MISMATCH")

    def test_unconfigured_derivreport_is_structured_error(self):
        pipeline = AssemblyPipeline(self.repo, None)
        with self.assertRaises(AssemblyError) as ctx:
            pipeline.submit(self.run, self.paths["case"], self.paths["deriv"])
        self.assertEqual(ctx.exception.code, "DERIVREPORT_NOT_CONFIGURED")

    def test_client_polls_task(self):
        def transport(method, url, body, timeout, headers=None):
            if url.endswith("/api/auth/login"):
                return 200, {"token": "tok"}
            return 200, {"task_id": "DR-1", "state": "DONE"}

        client = DerivReportClient("http://dr", username="u", password="p", transport=transport)
        status, body = client.get_task("DR-1")
        self.assertEqual(status, 200)
        self.assertEqual(body["state"], "DONE")


if __name__ == "__main__":
    unittest.main()
