import os
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pymongo import MongoClient

from app.mongo_repository import MongoRunRepository  # noqa: E402
from app.identity import EntityCandidate  # noqa: E402
from test_user_risk_evidence import example_payload  # noqa: E402
from app.riskcase_gate import assess_riskcase_gate  # noqa: E402
from app.user_risk_evidence import packet_from_user_evidence  # noqa: E402
from dataclasses import asdict


class MongoRepositoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = MongoClient(os.environ.get("TEST_MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev"), serverSelectionTimeoutMS=3000)
        cls.client.admin.command("ping")

    @classmethod
    def tearDownClass(cls):
        cls.client.close()

    def setUp(self):
        self.db = self.client[f"risk_test_{uuid4().hex}"]
        self.repo = MongoRunRepository(self.db)
        self.repo.ensure_indexes()

    def test_create_persists_run_event_and_outbox_together(self):
        run = self.repo.create("湖南裕能", "request-1", "run-1", "gen-1")
        self.assertEqual(run.task_id, "run-1")
        self.assertEqual(self.db.runs.count_documents({}), 1)
        self.assertEqual(self.db.events.count_documents({"task_id": "run-1"}), 1)
        self.assertEqual(self.db.outbox.count_documents({"task_id": "run-1", "delivered": False}), 1)

    def test_duplicate_idempotency_key_returns_original_without_second_intent(self):
        first = self.repo.create("湖南裕能", "request-1", "run-1", "gen-1")
        second = self.repo.create("湖南裕能", "request-1", "run-2", "gen-2")
        self.assertEqual(second.task_id, first.task_id)
        self.assertEqual(self.db.outbox.count_documents({}), 1)

    def test_get_unknown_run_returns_none(self):
        self.assertIsNone(self.repo.get("missing"))

    def test_user_risk_evidence_creates_atomic_new_generation(self):
        original = self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        updated = self.repo.submit_user_risk_evidence("run-1", 1, example_payload(), "gen-2")
        self.assertEqual(updated.company_id, original.company_id)
        self.assertEqual(updated.identity_status, "CONFIRMED")
        self.assertNotEqual(updated.input_hash, original.input_hash)
        self.assertEqual(updated.input_version, 2)
        self.assertEqual(self.repo.user_risk_evidence("run-1", "gen-2")["commodity"], "碳酸锂")
        self.assertIsNone(self.repo.user_risk_evidence("run-1", "gen-1"))
        self.assertEqual(self.db.outbox.count_documents({"task_id": "run-1"}), 2)
        with self.assertRaisesRegex(ValueError, "INPUT_VERSION_CONFLICT"):
            self.repo.submit_user_risk_evidence("run-1", 1, example_payload(), "gen-3")
        self.assertEqual(self.db.user_risk_evidence.count_documents({}), 1)

    def test_unconfirmed_entity_cannot_submit_evidence(self):
        self.repo.create("不在主体库", "req-1", "run-1", "gen-1")
        with self.assertRaisesRegex(ValueError, "ENTITY_NOT_CONFIRMED"):
            self.repo.submit_user_risk_evidence("run-1", 1, example_payload(), "gen-2")
        self.assertEqual(self.db.user_risk_evidence.count_documents({}), 0)

    def test_retry_after_evidence_stage_error_preserves_user_record(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        submitted = self.repo.submit_user_risk_evidence("run-1", 1, example_payload(), "gen-2")
        self.repo.claim_created("run-1", "gen-2", "worker-1", input_hash=submitted.input_hash)
        self.repo.finish_system_error("run-1", "gen-2", "worker-1", input_hash=submitted.input_hash)
        retried = self.repo.retry_run("run-1", 2, "gen-3")
        record = self.repo.user_risk_evidence("run-1", "gen-3")
        self.assertIsNotNone(record)
        self.assertEqual(record["verification_status"], "USER_PROVIDED_UNCORROBORATED")
        self.assertEqual(record["links"][0]["reference_id"], "run-1:gen-3:user-risk:1")
        self.assertEqual(retried.input_hash, submitted.input_hash)

    def test_local_review_is_bound_to_current_generation_and_does_not_publish(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        run = self.repo.submit_user_risk_evidence("run-1", 1, example_payload(), "gen-2")
        self.assertTrue(self.repo.claim_created("run-1", "gen-2", "worker-1", input_hash=run.input_hash))
        packet = packet_from_user_evidence(run, self.repo.user_risk_evidence("run-1", "gen-2"))
        gate = asdict(assess_riskcase_gate(run, None, packet))
        self.assertTrue(self.repo.finish_need_more_data("run-1", "gen-2", "worker-1",
                                                    input_hash=run.input_hash, riskcase_gate=gate,
                                                    gap_code="RISKCASE_REVIEW_PENDING"))
        candidate = self.repo.riskcase_candidate("run-1")
        self.assertEqual(candidate["status"], "STRUCTURAL_COMPLETE_UNREVIEWED")
        review = self.repo.record_local_risk_review("run-1", 2, "gen-2", "ACCEPT_AS_USER_PROVIDED",
                                                    "reviewer-A", "仅接受为用户陈述及条件性路径")
        self.assertEqual(review["reviewer_authentication"], "NOT_VERIFIED")
        self.assertEqual(self.repo.riskcase_candidate("run-1")["local_review"]["decision"],
                         "ACCEPT_AS_USER_PROVIDED")
        self.assertEqual(self.repo.riskcase_candidate("run-1")["status"], "LOCAL_ACCEPT_RECORDED")
        self.assertIn("REVIEWER_AUTHENTICATION_NOT_VERIFIED",
                      self.repo.riskcase_candidate("run-1")["gap_codes"])
        self.assertEqual(self.repo.get("run-1").report_status, "NOT_GENERATED")
        with self.assertRaisesRegex(ValueError, "REVIEW_ALREADY_RECORDED"):
            self.repo.record_local_risk_review("run-1", 2, "gen-2", "RETURN_FOR_CORRECTION",
                                               "reviewer-B", "需要更正采购证据范围")
        self.repo.update_input("run-1", 2, {"company_name": "牧原股份"}, "gen-3")
        self.assertIsNone(self.repo.riskcase_candidate("run-1"))
        self.assertNotIn("last_local_review_generation_id", self.db.runs.find_one({"task_id": "run-1"}))

    def test_review_rejects_stale_generation_and_unready_gate(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.repo.submit_user_risk_evidence("run-1", 1, example_payload(), "gen-2")
        with self.assertRaisesRegex(ValueError, "RISKCASE_GATE_NOT_READY"):
            self.repo.record_local_risk_review("run-1", 2, "gen-2", "ACCEPT_AS_USER_PROVIDED",
                                               "reviewer-A", "证据结构可以接受为用户陈述")
        with self.assertRaisesRegex(ValueError, "INPUT_VERSION_CONFLICT"):
            self.repo.record_local_risk_review("run-1", 1, "gen-2", "ACCEPT_AS_USER_PROVIDED",
                                               "reviewer-A", "证据结构可以接受为用户陈述")
        with self.assertRaisesRegex(ValueError, "REVIEW_GENERATION_CONFLICT"):
            self.repo.record_local_risk_review("run-1", 2, "gen-1", "ACCEPT_AS_USER_PROVIDED",
                                               "reviewer-A", "证据结构可以接受为用户陈述")

    def test_returned_local_review_keeps_user_claim_unverified(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        run = self.repo.submit_user_risk_evidence("run-1", 1, example_payload(), "gen-2")
        self.repo.claim_created("run-1", "gen-2", "worker-1", input_hash=run.input_hash)
        packet = packet_from_user_evidence(run, self.repo.user_risk_evidence("run-1", "gen-2"))
        gate = asdict(assess_riskcase_gate(run, None, packet))
        self.repo.finish_need_more_data("run-1", "gen-2", "worker-1", input_hash=run.input_hash,
                                        riskcase_gate=gate, gap_code="RISKCASE_REVIEW_PENDING")
        self.repo.record_local_risk_review("run-1", 2, "gen-2", "RETURN_FOR_CORRECTION",
                                           "reviewer-A", "商品采购描述缺少明确适用范围")
        candidate = self.repo.riskcase_candidate("run-1")
        self.assertEqual(candidate["status"], "LOCAL_RETURN_RECORDED")
        self.assertIn("LOCAL_REVIEW_RETURNED", candidate["gap_codes"])
        self.assertEqual(candidate["links"][0]["verification_status"], "USER_PROVIDED_UNCORROBORATED")
        self.assertFalse(candidate["report_ready"])

    def test_current_audit_excludes_raw_text_and_superseded_records(self):
        self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        run = self.repo.submit_user_risk_evidence("run-1", 1, example_payload(), "gen-2")
        self.repo.claim_created("run-1", "gen-2", "worker-1", input_hash=run.input_hash)
        packet = packet_from_user_evidence(run, self.repo.user_risk_evidence("run-1", "gen-2"))
        gate = asdict(assess_riskcase_gate(run, None, packet))
        self.repo.finish_need_more_data("run-1", "gen-2", "worker-1", input_hash=run.input_hash,
                                        riskcase_gate=gate, gap_code="RISKCASE_REVIEW_PENDING")
        self.repo.record_local_risk_review("run-1", 2, "gen-2", "ACCEPT_AS_USER_PROVIDED",
                                           "reviewer-A", "仅接受为用户陈述及条件性风险路径")
        audit = self.repo.current_audit("run-1")
        self.assertEqual(audit["generation_id"], "gen-2")
        self.assertEqual(audit["identity"]["status"], "CONFIRMED")
        self.assertEqual(audit["source_catalog"]["source_ids"],
                         ["HYNE-2025-ANNUAL", "HYNE-2026-H1", "HYNE-2026-Q3"])
        self.assertEqual(audit["user_risk_evidence"]["verification_status"],
                         "USER_PROVIDED_UNCORROBORATED")
        self.assertNotIn("commodity", audit["user_risk_evidence"])
        self.assertTrue(audit["riskcase_gate"]["structural_eligible"])
        self.assertEqual(audit["local_review"]["reviewer_authentication"], "NOT_VERIFIED")
        self.assertEqual(audit["report_status"], "NOT_GENERATED")
        self.assertNotIn("本企业采购碳酸锂", str(audit))
        self.assertNotIn("reviewer-A", str(audit))
        self.repo.update_input("run-1", 2, {"company_name": "牧原股份"}, "gen-3")
        current = self.repo.current_audit("run-1")
        self.assertEqual(current["generation_id"], "gen-3")
        self.assertIsNone(current["user_risk_evidence"])
        self.assertIsNone(current["riskcase_gate"])
        self.assertIsNone(current["local_review"])
        self.assertEqual(current["source_catalog"]["source_ids"], [])

    def test_same_idempotency_key_with_different_company_is_rejected(self):
        self.repo.create("湖南裕能", "request-1", "run-1", "gen-1")
        with self.assertRaises(ValueError):
            self.repo.create("牧原股份", "request-1", "run-2", "gen-2")

    def test_update_input_creates_new_generation_and_outbox_intent(self):
        original = self.repo.create("湖南裕能", "request-1", "run-1", "gen-1")
        updated = self.repo.update_input("run-1", 1, {"company_name": "牧原股份"}, "gen-2")
        self.assertEqual(updated.input_version, 2)
        self.assertNotEqual(updated.input_hash, original.input_hash)
        self.assertEqual(updated.generation_id, "gen-2")
        self.assertEqual(self.db.outbox.count_documents({"task_id": "run-1"}), 2)
        self.assertEqual(self.db.events.count_documents({"task_id": "run-1", "status": "CREATED"}), 2)
        self.assertFalse(self.repo.claim_created("run-1", "gen-1", "old-worker"))

    def test_update_input_rejects_stale_object_version(self):
        self.repo.create("湖南裕能", "request-1", "run-1", "gen-1")
        self.repo.update_input("run-1", 1, {"company_name": "湖南裕能"}, "gen-2")
        with self.assertRaises(ValueError):
            self.repo.update_input("run-1", 1, {"company_name": "湖南裕能"}, "gen-3")
        self.assertEqual(self.db.outbox.count_documents({"task_id": "run-1"}), 2)

    def test_unique_identity_cannot_be_confirmed_again(self):
        self.repo.create("湖南裕能", "request-1", "run-1", "gen-1")
        with self.assertRaisesRegex(ValueError, "IDENTITY_NOT_AMBIGUOUS"):
            self.repo.confirm_company("run-1", 1, "301358.SZ", "gen-2")
        self.assertEqual(self.db.outbox.count_documents({"task_id": "run-1"}), 1)

    def test_unique_pilot_identity_is_confirmed_on_create_and_idempotent_retry(self):
        first = self.repo.create("湖南裕能", "req-unique", "run-u1", "gen-u1")
        self.assertEqual(first.identity_status, "CONFIRMED")
        self.assertEqual(first.company_id, "301358.SZ")
        self.assertEqual(first.company_name, "湖南裕能新能源电池材料股份有限公司")
        second = self.repo.create("湖南裕能", "req-unique", "run-u2", "gen-u2")
        self.assertEqual(second.task_id, first.task_id)
        self.assertEqual(self.db.outbox.count_documents({"task_id": first.task_id}), 1)

    def test_ambiguous_identity_pauses_until_current_version_candidate_is_chosen(self):
        candidates = (
            EntityCandidate("A", "甲公司", ("同名企业",), "SRC-A", "https://example.test/a", "第 1 页"),
            EntityCandidate("B", "乙公司", ("同名企业",), "SRC-B", "https://example.test/b", "第 1 页"),
        )
        repo = MongoRunRepository(self.db, candidate_resolver=lambda name: candidates if name == "同名企业" else ())
        run = repo.create("同名企业", "req-amb", "run-amb", "gen-1")
        self.assertEqual(run.status, "IDENTITY_AMBIGUOUS")
        self.assertEqual(self.db.outbox.count_documents({"task_id": "run-amb"}), 0)
        self.assertEqual([c.company_id for c in repo.candidates_for_run(run)], ["A", "B"])
        with self.assertRaisesRegex(ValueError, "CANDIDATE_NOT_FOUND"):
            repo.confirm_company("run-amb", 1, "OTHER", "gen-2")
        chosen = repo.confirm_company("run-amb", 1, "B", "gen-2")
        self.assertEqual(chosen.status, "CREATED")
        self.assertEqual(chosen.company_id, "B")
        self.assertEqual(self.db.outbox.count_documents({"task_id": "run-amb"}), 1)
        with self.assertRaisesRegex(ValueError, "INPUT_VERSION_CONFLICT"):
            repo.confirm_company("run-amb", 1, "A", "gen-3")

    def test_name_correction_resolves_identity_again_without_inheriting_old_choice(self):
        run = self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        self.assertEqual(run.identity_status, "CONFIRMED")
        changed = self.repo.update_input("run-1", 1, {"company_name": "牧原股份"}, "gen-2")
        self.assertEqual(changed.identity_status, "UNCONFIRMED")
        self.assertIsNone(changed.company_id)
        restored = self.repo.update_input("run-1", 2, {"company_name": "湖南裕能"}, "gen-3")
        self.assertEqual(restored.identity_status, "CONFIRMED")
        self.assertEqual(restored.company_id, "301358.SZ")

    def test_two_workers_cannot_claim_same_created_generation(self):
        run = self.repo.create("湖南裕能", "req-1", "run-1", "gen-1")
        barrier = Barrier(2)

        def claim(worker_id):
            barrier.wait()
            return self.repo.claim_created("run-1", "gen-1", worker_id,
                                           input_hash=run.input_hash)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(claim, ("worker-a", "worker-b")))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(self.db.events.count_documents(
            {"task_id": "run-1", "status": "RESEARCHING"}), 1)


if __name__ == "__main__":
    unittest.main()
