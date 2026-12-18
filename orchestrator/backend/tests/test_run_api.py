import os
import sys
import unittest
from dataclasses import asdict, replace
from unittest.mock import patch
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from pymongo import MongoClient

from app.main import create_app  # noqa: E402
from app.mongo_repository import MongoRunRepository  # noqa: E402
from app.riskcase_gate import assess_riskcase_gate  # noqa: E402
from app.identity import EntityCandidate  # noqa: E402
from test_user_risk_evidence import example_payload  # noqa: E402
from app.user_risk_evidence import packet_from_user_evidence  # noqa: E402
from app.sources import FixtureSource  # noqa: E402
from app.cli import snapshot_store_for  # noqa: E402


class RunApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mongo = MongoClient(os.environ.get("TEST_MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev"), serverSelectionTimeoutMS=3000)
        cls.mongo.admin.command("ping")

    @classmethod
    def tearDownClass(cls):
        cls.mongo.close()

    def setUp(self):
        repo = MongoRunRepository(self.mongo[f"risk_test_{uuid4().hex}"])
        repo.ensure_indexes()
        self.repo = repo
        self.client = TestClient(create_app(repo))

    def test_create_and_read_task(self):
        response = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"}, headers={"Idempotency-Key": "req-1"})
        self.assertEqual(response.status_code, 201)
        task_id = response.json()["task_id"]
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}").json()["status"], "CREATED")

    def test_sources_endpoint_shows_only_current_confirmed_pilot_leads(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        task_id = created["task_id"]
        response = self.client.get(f"/api/v1/runs/{task_id}/sources")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["generation_id"], created["generation_id"])
        self.assertEqual(body["status"], "MANUAL_LEADS_ONLY")
        self.assertEqual(len(body["sources"]), 3)
        self.assertEqual(body["sources"][0]["permissions"]["AUTOMATED_FETCH"], "UNKNOWN")
        self.assertIsNone(body["sources"][0]["content_hash"])
        corrected = self.client.post(f"/api/v1/runs/{task_id}/inputs", json={
            "expected_version": 1, "payload": {"company_name": "牧原股份"}}).json()
        after = self.client.get(f"/api/v1/runs/{task_id}/sources").json()
        self.assertEqual(after["generation_id"], corrected["generation_id"])
        self.assertEqual(after["sources"], [])
        self.assertIn("ENTITY_NOT_CONFIRMED", after["gap_codes"])

    def test_sources_rejects_concurrent_generation_change(self):
        run = self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        with patch.object(self.repo, "get", side_effect=[run, replace(run, generation_id="gen-2")]):
            response = self.client.get("/api/v1/runs/run-1/sources")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"], "SOURCE_LEADS_GENERATION_CHANGED")

    def test_demo_sources_do_not_mix_with_official_filing_leads(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能", "run_mode": "demo"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        body = self.client.get(f"/api/v1/runs/{created['task_id']}/sources").json()
        self.assertEqual(body["sources"], [])
        self.assertEqual(body["status"], "DISABLED_FOR_DEMO")

    def test_demo_preview_requires_current_completed_fixture_and_keeps_official_report_closed(self):
        self.assertEqual(self.client.get("/api/v1/runs/missing/demo-report-preview").status_code, 404)
        live = self.repo.create("湖南裕能", "req-live", "run-live", "gen-live")
        self.assertEqual(self.client.get(f"/api/v1/runs/{live.task_id}/demo-report-preview").status_code, 409)
        demo = self.repo.create("湖南裕能", "req-demo", "run-demo", "gen-demo", run_mode="demo")
        url = f"/api/v1/runs/{demo.task_id}/demo-report-preview"
        self.assertEqual(self.client.get(url).status_code, 409)
        self.repo.db.runs.update_one({"task_id": demo.task_id}, {"$set": {
            "status": "NEED_MORE_DATA", "gap_code": "DEMO_ONLY_SOURCE"}})
        source = FixtureSource().load(demo.company_name)
        ref = asdict(snapshot_store_for(self.repo.db.name).write_demo(demo.task_id, demo.generation_id, source))
        self.addCleanup((Path(__file__).resolve().parents[2] / ref["relative_path"]).unlink, missing_ok=True)
        self.repo.db.source_checkpoints.insert_one({
            "task_id": demo.task_id, "generation_id": demo.generation_id,
            "input_hash": demo.input_hash, "demo_only": True,
            "quantity": asdict(source.quantity), "snapshot_ref": ref,
        })
        result = self.client.get(url)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["generation_id"], demo.generation_id)
        self.assertEqual(len(result.json()["chapters"]), 12)
        self.assertEqual(result.json()["status"], "PREVIEW_ONLY")
        self.assertEqual(self.client.get(f"/api/v1/runs/{demo.task_id}/report").status_code, 409)
        self.repo.update_input(demo.task_id, 1, {"company_name": "牧原股份"}, "gen-new")
        self.assertEqual(self.client.get(url).status_code, 409)

    def test_demo_preview_rejects_checkpoint_hash_and_concurrent_generation_change(self):
        demo = self.repo.create("湖南裕能", "req-demo", "run-demo", "gen-demo", run_mode="demo")
        self.repo.db.runs.update_one({"task_id": demo.task_id}, {"$set": {
            "status": "NEED_MORE_DATA", "gap_code": "DEMO_ONLY_SOURCE"}})
        self.repo.db.source_checkpoints.insert_one({
            "task_id": demo.task_id, "generation_id": demo.generation_id,
            "input_hash": "wrong", "demo_only": True,
            "quantity": asdict(FixtureSource().load("湖南裕能").quantity),
        })
        url = f"/api/v1/runs/{demo.task_id}/demo-report-preview"
        self.assertEqual(self.client.get(url).status_code, 409)
        self.repo.db.source_checkpoints.update_one({"task_id": demo.task_id},
                                                    {"$set": {"input_hash": demo.input_hash}})
        self.assertEqual(self.client.get(url).status_code, 409)  # no snapshot reference
        source = FixtureSource().load(demo.company_name)
        ref = asdict(snapshot_store_for(self.repo.db.name).write_demo(demo.task_id, demo.generation_id, source))
        path = Path(__file__).resolve().parents[2] / ref["relative_path"]
        self.addCleanup(path.unlink, missing_ok=True)
        self.repo.db.source_checkpoints.update_one({"task_id": demo.task_id},
                                                    {"$set": {"snapshot_ref": ref}})
        self.repo.db.source_checkpoints.update_one({"task_id": demo.task_id},
                                                    {"$set": {"quantity.value": 1999}})
        self.assertEqual(self.client.get(url).status_code, 409)  # DB copy diverges
        self.repo.db.source_checkpoints.update_one({"task_id": demo.task_id},
                                                    {"$set": {"quantity.value": 2000}})
        original_bytes = path.read_bytes()
        path.write_bytes(b"corrupt")
        self.assertEqual(self.client.get(url).status_code, 409)  # on-disk snapshot corrupt
        path.write_bytes(original_bytes)
        original = self.repo.get
        with patch.object(self.repo, "get", side_effect=[original(demo.task_id),
                                                         replace(original(demo.task_id), generation_id="gen-new")]):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"], "DEMO_PREVIEW_GENERATION_CHANGED")

    def test_audit_api_returns_current_metadata_without_raw_user_statements(self):
        self.assertEqual(self.client.get("/api/v1/runs/missing/audit").status_code, 404)
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        task_id = created["task_id"]
        submitted = self.client.post(f"/api/v1/runs/{task_id}/risk-evidence", json={
            "expected_version": 1, "payload": example_payload()}).json()
        response = self.client.get(f"/api/v1/runs/{task_id}/audit")
        self.assertEqual(response.status_code, 200)
        audit = response.json()
        self.assertEqual(audit["generation_id"], submitted["generation_id"])
        self.assertEqual(audit["source_catalog"]["permissions"]["HYNE-2026-Q3"]["MODEL_TRANSFER"],
                         "UNKNOWN")
        self.assertEqual(audit["user_risk_evidence"]["verification_status"],
                         "USER_PROVIDED_UNCORROBORATED")
        self.assertIsNone(audit["riskcase_gate"])
        self.assertNotIn("本企业采购碳酸锂", response.text)
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/report").status_code, 409)

    def test_same_key_returns_same_task(self):
        first = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"}, headers={"Idempotency-Key": "req-1"})
        second = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"}, headers={"Idempotency-Key": "req-1"})
        self.assertEqual(first.json()["task_id"], second.json()["task_id"])

    def test_report_not_ready_is_explicit(self):
        response = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"}, headers={"Idempotency-Key": "req-1"})
        task_id = response.json()["task_id"]
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.status_code, 409)
        self.assertEqual(report.json()["code"], "REPORT_NOT_READY")
        self.assertEqual(report.json()["next_action"], "WAIT_FOR_RESEARCH")

    def test_empty_company_is_rejected(self):
        response = self.client.post("/api/v1/runs", json={"company_name": " "}, headers={"Idempotency-Key": "req-1"})
        self.assertEqual(response.status_code, 422)

    def test_submit_and_read_user_risk_evidence(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        task_id = created["task_id"]
        submitted = self.client.post(f"/api/v1/runs/{task_id}/risk-evidence", json={
            "expected_version": 1, "payload": example_payload()})
        self.assertEqual(submitted.status_code, 200)
        self.assertEqual(submitted.json()["input_version"], 2)
        evidence = self.client.get(f"/api/v1/runs/{task_id}/risk-evidence")
        self.assertEqual(evidence.status_code, 200)
        self.assertEqual(evidence.json()["verification_status"], "USER_PROVIDED_UNCORROBORATED")
        self.assertEqual(self.client.post(f"/api/v1/runs/{task_id}/risk-evidence", json={
            "expected_version": 1, "payload": example_payload()}).status_code, 409)
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/report").status_code, 409)

    def test_pending_user_path_reports_business_review_action(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        updated = self.client.post(f"/api/v1/runs/{created['task_id']}/risk-evidence", json={
            "expected_version": 1, "payload": example_payload()}).json()
        self.repo.claim_created(created["task_id"], updated["generation_id"], "worker-1",
                                input_hash=updated["input_hash"])
        self.repo.finish_need_more_data(created["task_id"], updated["generation_id"], "worker-1",
                                        input_hash=updated["input_hash"], gap_code="RISKCASE_REVIEW_PENDING")
        report = self.client.get(f"/api/v1/runs/{created['task_id']}/report")
        self.assertEqual(report.json()["next_action"], "WAIT_FOR_BUSINESS_REVIEW")

    def test_riskcase_candidate_and_local_review_api_do_not_release_report(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        task_id = created["task_id"]
        submitted = self.client.post(f"/api/v1/runs/{task_id}/risk-evidence", json={
            "expected_version": 1, "payload": example_payload()}).json()
        candidate = self.client.get(f"/api/v1/runs/{task_id}/riskcase-candidate")
        self.assertEqual(candidate.status_code, 200)
        self.assertEqual(candidate.json()["links"][3]["allowed_claim_scope"], "CONDITIONAL_ONLY")
        body = {"expected_version": 2, "generation_id": submitted["generation_id"],
                "decision": "ACCEPT_AS_USER_PROVIDED", "reviewer_reference": "reviewer-A",
                "rationale": "仅接受为用户陈述和条件性风险路径"}
        self.assertEqual(self.client.post(f"/api/v1/runs/{task_id}/riskcase-review", json=body).status_code, 409)
        run = self.repo.get(task_id)
        self.repo.claim_created(task_id, run.generation_id, "worker-1", input_hash=run.input_hash)
        evidence = self.repo.user_risk_evidence(task_id, run.generation_id)
        gate = asdict(assess_riskcase_gate(run, None, packet_from_user_evidence(run, evidence)))
        self.repo.finish_need_more_data(task_id, run.generation_id, "worker-1", input_hash=run.input_hash,
                                        riskcase_gate=gate, gap_code="RISKCASE_REVIEW_PENDING")
        review = self.client.post(f"/api/v1/runs/{task_id}/riskcase-review", json=body)
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.json()["reviewer_authentication"], "NOT_VERIFIED")
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/riskcase-candidate").json()
                         ["local_review"]["decision"], "ACCEPT_AS_USER_PROVIDED")
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/report").status_code, 409)
        self.assertEqual(self.client.post(f"/api/v1/runs/{task_id}/riskcase-review", json=body).status_code, 409)

    def test_user_evidence_rejects_forged_public_claim(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        payload = example_payload()
        payload["links"][0]["reference_id"] = "forged"
        result = self.client.post(f"/api/v1/runs/{created['task_id']}/risk-evidence", json={
            "expected_version": 1, "payload": payload})
        self.assertEqual(result.status_code, 422)

    def test_corrected_company_hides_prior_user_risk_evidence(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        task_id = created["task_id"]
        self.client.post(f"/api/v1/runs/{task_id}/risk-evidence", json={
            "expected_version": 1, "payload": example_payload()})
        changed = self.client.post(f"/api/v1/runs/{task_id}/inputs", json={
            "expected_version": 2, "payload": {"company_name": "牧原股份"}})
        self.assertEqual(changed.status_code, 200)
        hidden = self.client.get(f"/api/v1/runs/{task_id}/risk-evidence")
        self.assertEqual(hidden.status_code, 409)

    def test_demo_task_rejects_user_risk_evidence(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能", "run_mode": "demo"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        result = self.client.post(f"/api/v1/runs/{created['task_id']}/risk-evidence", json={
            "expected_version": 1, "payload": example_payload()})
        self.assertEqual(result.status_code, 422)
        self.assertEqual(result.json()["detail"], "USER_RISK_EVIDENCE_NOT_ALLOWED_IN_DEMO")

    def test_same_key_for_different_company_is_conflict(self):
        self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"}, headers={"Idempotency-Key": "req-1"})
        response = self.client.post("/api/v1/runs", json={"company_name": "牧原股份"}, headers={"Idempotency-Key": "req-1"})
        self.assertEqual(response.status_code, 409)

    def test_input_update_changes_generation_and_rejects_stale_version(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"}, headers={"Idempotency-Key": "req-1"}).json()
        task_id = created["task_id"]
        changed = self.client.post(f"/api/v1/runs/{task_id}/inputs", json={
            "expected_version": 1, "payload": {"company_name": "牧原股份"},
        })
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json()["input_version"], 2)
        self.assertNotEqual(changed.json()["generation_id"], created["generation_id"])
        stale = self.client.post(f"/api/v1/runs/{task_id}/inputs", json={
            "expected_version": 1, "payload": {"company_name": "湖南裕能"},
        })
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["detail"], "INPUT_VERSION_CONFLICT")

    def test_input_update_for_unknown_task_is_404(self):
        response = self.client.post("/api/v1/runs/missing/inputs", json={
            "expected_version": 1, "payload": {"company_name": "湖南裕能"},
        })
        self.assertEqual(response.status_code, 404)

    def test_missing_data_reason_is_exposed_to_client(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"}, headers={"Idempotency-Key": "req-1"}).json()
        task_id = created["task_id"]
        generation_id = created["generation_id"]
        self.repo.claim_created(task_id, generation_id, "worker-1")
        self.repo.finish_need_more_data(task_id, generation_id, "worker-1")
        response = self.client.get(f"/api/v1/runs/{task_id}")
        self.assertEqual(response.json()["gap_code"], "LIVE_SOURCE_UNAVAILABLE")
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.json()["next_action"], "PROVIDE_AUTHORIZED_SOURCE")

    def test_unsupported_input_field_is_rejected_without_new_generation(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        response = self.client.post(f"/api/v1/runs/{created['task_id']}/inputs", json={
            "expected_version": 1, "payload": {"company_name": "湖南裕能", "api_key": "should-not-store"},
        })
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.repo.get(created["task_id"]).input_version, 1)
        self.assertEqual(self.repo.db.outbox.count_documents({"task_id": created["task_id"]}), 1)

    def test_non_string_company_correction_is_rejected(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        response = self.client.post(f"/api/v1/runs/{created['task_id']}/inputs", json={
            "expected_version": 1, "payload": {"company_name": None},
        })
        self.assertEqual(response.status_code, 422)

    def test_demo_mode_is_explicit_and_cannot_reuse_live_request_key(self):
        live = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                headers={"Idempotency-Key": "req-1"})
        self.assertEqual(live.json()["run_mode"], "live")
        demo = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能", "run_mode": "demo"},
                                headers={"Idempotency-Key": "req-1"})
        self.assertEqual(demo.status_code, 409)
        explicit = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能", "run_mode": "demo"},
                                    headers={"Idempotency-Key": "req-2"})
        self.assertEqual(explicit.json()["run_mode"], "demo")

    def test_demo_checkpoint_exposes_provenance_for_current_generation_only(self):
        run = self.repo.create("湖南裕能", "req-1", "run-1", "gen-1", run_mode="demo")
        self.repo.claim_created("run-1", "gen-1", "worker-1")
        checkpoint = {"company_name": "湖南裕能", "demo_only": True, "quantity": {
            "value": 2000, "unit": "吨/月", "source_type": "DEMO_ASSUMPTION",
            "field_status": "UNKNOWN", "reference_id": "mvp-fixture-v1",
        }}
        self.repo.finish_need_more_data("run-1", "gen-1", "worker-1", gap_code="DEMO_ONLY_SOURCE",
                                        input_hash=run.input_hash, source_checkpoint=checkpoint)
        response = self.client.get("/api/v1/runs/run-1/source-checkpoint")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["quantity"]["source_type"], "DEMO_ASSUMPTION")
        self.assertEqual(response.json()["generation_id"], "gen-1")
        self.repo.update_input("run-1", 1, {"company_name": "湖南裕能"}, "gen-2")
        old = self.client.get("/api/v1/runs/run-1/source-checkpoint")
        self.assertEqual(old.status_code, 409)
        self.assertEqual(old.json()["code"], "SOURCE_CHECKPOINT_NOT_READY")

    def test_riskcase_gate_explains_missing_evidence_and_hides_old_generation(self):
        run = self.repo.create("牧原股份", "req-1", "run-1", "gen-1")
        self.repo.claim_created("run-1", "gen-1", "worker-1")
        self.repo.finish_need_more_data("run-1", "gen-1", "worker-1", input_hash=run.input_hash,
                                        riskcase_gate=asdict(assess_riskcase_gate(run, None)))
        response = self.client.get("/api/v1/runs/run-1/riskcase-gate")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["eligible"])
        self.assertIn("ENTITY_NOT_CONFIRMED", response.json()["gap_codes"])
        self.repo.update_input("run-1", 1, {"company_name": "牧原股份"}, "gen-2")
        old = self.client.get("/api/v1/runs/run-1/riskcase-gate")
        self.assertEqual(old.status_code, 409)

    def test_events_expose_current_generation_progress(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        self.repo.claim_created(created["task_id"], created["generation_id"], "worker-1")
        response = self.client.get(f"/api/v1/runs/{created['task_id']}/events")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([event["status"] for event in response.json()["events"]], ["CREATED", "RESEARCHING"])
        self.assertTrue(all("occurred_at" in event for event in response.json()["events"]))

    def test_unique_pilot_candidate_is_confirmed_automatically(self):
        run = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                               headers={"Idempotency-Key": "req-1"}).json()
        task_id = run["task_id"]
        self.assertEqual(run["identity_status"], "CONFIRMED")
        self.assertEqual(run["company_id"], "301358.SZ")
        candidates = self.client.get(f"/api/v1/runs/{task_id}/company-candidates")
        self.assertEqual(candidates.status_code, 200)
        self.assertEqual(candidates.json()["generation_id"], run["generation_id"])
        self.assertEqual(candidates.json()["candidates"][0]["company_id"], "301358.SZ")
        self.assertIn("static.cninfo.com.cn", candidates.json()["candidates"][0]["source_url"])
        unnecessary = self.client.post(f"/api/v1/runs/{task_id}/company-confirmation",
                                       json={"expected_version": 1, "company_id": "301358.SZ"})
        self.assertEqual(unnecessary.status_code, 409)
        self.assertEqual(unnecessary.json()["detail"], "IDENTITY_NOT_AMBIGUOUS")
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}").json()["input_version"], 1)
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/report").status_code, 409)

    def test_ambiguous_candidates_require_current_version_choice(self):
        candidates = (
            EntityCandidate("A", "甲公司", ("同名企业",), "SRC-A", "https://example.test/a", "第 1 页"),
            EntityCandidate("B", "乙公司", ("同名企业",), "SRC-B", "https://example.test/b", "第 1 页"),
        )
        repo = MongoRunRepository(self.repo.db, candidate_resolver=lambda name: candidates if name == "同名企业" else ())
        client = TestClient(create_app(repo))
        run = client.post("/api/v1/runs", json={"company_name": "同名企业"},
                          headers={"Idempotency-Key": "req-1"}).json()
        task_id = run["task_id"]
        self.assertEqual(run["status"], "IDENTITY_AMBIGUOUS")
        self.assertEqual(self.repo.db.outbox.count_documents({"task_id": task_id}), 0)
        self.assertEqual(len(client.get(f"/api/v1/runs/{task_id}/company-candidates").json()["candidates"]), 2)
        self.assertEqual(client.get(f"/api/v1/runs/{task_id}/report").json()["next_action"],
                         "CONFIRM_LEGAL_ENTITY")
        forged = client.post(f"/api/v1/runs/{task_id}/company-confirmation",
                             json={"expected_version": 1, "company_id": "OTHER"})
        self.assertEqual(forged.status_code, 422)
        self.assertEqual(forged.json()["detail"], "CANDIDATE_NOT_FOUND")
        selected = client.post(f"/api/v1/runs/{task_id}/company-confirmation",
                               json={"expected_version": 1, "company_id": "B"})
        self.assertEqual(selected.status_code, 200)
        self.assertEqual(selected.json()["company_id"], "B")
        self.assertEqual(selected.json()["status"], "CREATED")
        stale = client.post(f"/api/v1/runs/{task_id}/company-confirmation",
                            json={"expected_version": 1, "company_id": "A"})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["detail"], "INPUT_VERSION_CONFLICT")

    def test_unknown_name_has_no_manual_candidates(self):
        run = self.client.post("/api/v1/runs", json={"company_name": "牧原股份"},
                               headers={"Idempotency-Key": "req-1"}).json()
        response = self.client.get(f"/api/v1/runs/{run['task_id']}/company-candidates")
        self.assertEqual(response.json()["candidates"], [])

    def test_system_error_can_be_retried_with_new_generation(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-1"}).json()
        task_id = created["task_id"]
        self.repo.claim_created(task_id, created["generation_id"], "worker-1")
        self.repo.finish_system_error(task_id, created["generation_id"], "worker-1",
                                      gap_code="SOURCE_STAGE_ERROR")
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.status_code, 409)
        self.assertEqual(report.json()["next_action"], "RETRY_LATER")
        retried = self.client.post(f"/api/v1/runs/{task_id}/retry",
                                   json={"expected_version": 1})
        self.assertEqual(retried.status_code, 200)
        self.assertEqual(retried.json()["status"], "CREATED")
        self.assertEqual(retried.json()["identity_status"], "CONFIRMED")
        self.assertEqual(retried.json()["input_version"], 2)
        self.assertNotEqual(retried.json()["generation_id"], created["generation_id"])
        stale = self.client.post(f"/api/v1/runs/{task_id}/retry",
                                 json={"expected_version": 1})
        self.assertEqual(stale.status_code, 409)

    # --- D3: official pipeline results on the API ---

    def _ready_run(self):
        from app.synthetic_pipeline import synthetic_pipeline as pipeline
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-d3"}).json()
        task_id, generation_id, input_hash = (created["task_id"], created["generation_id"],
                                              created["input_hash"])
        from app.worker import RunWorker
        run = self.repo.get(task_id)
        self.repo.claim_created(task_id, generation_id, "worker-1", input_hash=input_hash,
                                lease_token="token-1")
        produced: dict = {}
        expected = "RESEARCHING"
        for spec in pipeline(as_of="2026-10-29"):
            doc, _ = spec.fn(run, dict(produced))
            self.assertEqual(RunWorker._chain_violations(doc, produced), [])
            self.assertTrue(self.repo.submit_stage_bundle(
                task_id, generation_id, "worker-1", "token-1", input_hash, expected,
                spec.next_status, stage_key=spec.stage_key, collection=spec.collection, doc=doc))
            produced[doc["kind"]] = doc
            expected = spec.next_status
        self.assertTrue(self.repo.submit_stage_bundle(
            task_id, generation_id, "worker-1", "token-1", input_hash,
            expected, "REPORT_READY", terminal=True, report_status="REPORT_READY"))
        return created

    def test_report_returns_only_current_ready_body(self):
        created = self._ready_run()
        task_id = created["task_id"]
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.status_code, 200)
        body = report.json()
        self.assertEqual(body["kind"], "DerivReportResult")
        self.assertEqual(body["report_status"], "REPORT_READY")
        self.assertEqual(len(body["chapters"]), 12)
        self.assertNotIn("_id", body)

    def test_report_stays_409_for_created_task(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-d3-2"}).json()
        report = self.client.get(f"/api/v1/runs/{created['task_id']}/report")
        self.assertEqual(report.status_code, 409)
        self.assertEqual(report.json()["code"], "REPORT_NOT_READY")
        self.assertEqual(report.json()["next_action"], "WAIT_FOR_RESEARCH")

    def test_report_never_serves_old_generation_body(self):
        created = self._ready_run()
        task_id = created["task_id"]
        # Input correction supersedes the current generation.
        corrected = self.client.post(f"/api/v1/runs/{task_id}/inputs", json={
            "expected_version": created["input_version"],
            "payload": {"company_name": "湖南裕能新能源电池材料股份有限公司"}}).json()
        self.assertNotEqual(corrected["generation_id"], created["generation_id"])
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.status_code, 409)
        self.assertEqual(report.json()["code"], "REPORT_NOT_READY")

    def test_validation_failed_task_explains_next_action(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                   headers={"Idempotency-Key": "req-d3-3"}).json()
        task_id, generation_id = created["task_id"], created["generation_id"]
        self.repo.claim_created(task_id, generation_id, "worker-1",
                                input_hash=created["input_hash"], lease_token="token-1")
        self.repo.record_stage_gap(task_id, generation_id, "worker-1", "token-1",
                                   created["input_hash"], "RESEARCHING", "CONTRACT_MISMATCH",
                                   terminal_status="VALIDATION_FAILED", report_status="REPORT_BLOCKED")
        report = self.client.get(f"/api/v1/runs/{task_id}/report")
        self.assertEqual(report.status_code, 409)
        self.assertEqual(report.json()["status"], "VALIDATION_FAILED")
        self.assertEqual(report.json()["next_action"], "CORRECT_INPUT_AND_RETRY")

    def test_bundles_endpoint_tracks_current_generation_only(self):
        empty_task = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                      headers={"Idempotency-Key": "req-d3-4"}).json()
        empty = self.client.get(f"/api/v1/runs/{empty_task['task_id']}/bundles")
        self.assertEqual(empty.status_code, 409)
        self.assertEqual(empty.json()["code"], "BUNDLES_NOT_READY")
        created = self._ready_run()
        task_id = created["task_id"]
        summary = self.client.get(f"/api/v1/runs/{task_id}/bundles")
        self.assertEqual(summary.status_code, 200)
        stages = summary.json()["stages"]
        self.assertEqual(set(stages), {"riskcase", "derivative", "derivreport"})
        self.assertEqual(stages["riskcase"]["outcome"], "SUCCESS")
        self.assertEqual(stages["derivreport"]["report_status"], "REPORT_READY")
        self.assertEqual(summary.json()["generation_id"], created["generation_id"])

    def test_model_runs_require_current_generation_bundle(self):
        empty_task = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能"},
                                      headers={"Idempotency-Key": "req-d3-5"}).json()
        empty = self.client.get(f"/api/v1/runs/{empty_task['task_id']}/model-runs")
        self.assertEqual(empty.status_code, 409)
        self.assertEqual(empty.json()["code"], "MODEL_RUNS_NOT_READY")
        created = self._ready_run()
        body = self.client.get(f"/api/v1/runs/{created['task_id']}/model-runs").json()
        self.assertEqual(len(body["model_runs"]), 1)
        self.assertEqual(body["model_runs"][0]["validation_status"], "CHECKED")
        self.assertIn("synthetic", body["model_runs"][0]["model_version"])
        statuses = {p["proposal_id"]: p["branch_status"] for p in body["proposals"]}
        self.assertEqual(statuses["SYNTHETIC-PROPOSAL-1"], "QUANTIFIED")
        self.assertEqual(statuses["SYNTHETIC-PROPOSAL-OPT-1"], "VALUATION_SUSPENDED")

    def test_demo_task_never_exposes_pipeline_results(self):
        created = self.client.post("/api/v1/runs", json={"company_name": "湖南裕能", "run_mode": "demo"},
                                   headers={"Idempotency-Key": "req-d3-6"}).json()
        task_id = created["task_id"]
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/bundles").status_code, 409)
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/model-runs").status_code, 409)
        self.assertEqual(self.client.get(f"/api/v1/runs/{task_id}/report").status_code, 409)


if __name__ == "__main__":
    unittest.main()
