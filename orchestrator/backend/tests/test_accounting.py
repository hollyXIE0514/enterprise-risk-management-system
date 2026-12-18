"""Unit tests for hedge-accounting integration: payload checks, client, submission.

No services required: the transport and repository are stubs.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.accounting import (AccountingClient, accounting_input_report, build_accounting_payload,  # noqa: E402
                            submit_accounting)


def quantity(value):
    return {"value": value, "unit": "吨"}


def case_doc(**overrides):
    doc = {"kind": "CaseAnalysisBundle", "bundle_id": "CASE-1", "task_id": "run-1",
           "generation_id": "gen-1", "company_id": "CO-1", "company_name": "演示企业",
           "outcome": "SUCCESS", "identity_status": "CONFIRMED",
           "risk_paths": [{"risk_path_id": "RP-1"}]}
    doc.update(overrides)
    return doc


def derivatives_doc(**overrides):
    doc = {"kind": "DerivativesBundle", "bundle_id": "DERIV-1", "case_bundle_id": "CASE-1",
           "task_id": "run-1", "generation_id": "gen-1",
           "exposures": [{"exposure_id": "EXP-1", "quantity": quantity(100),
                          "locked_quantity": quantity(60), "open_quantity": quantity(40),
                          "hedge_existing": quantity(0), "unreconciled_quantity": quantity(0)}],
           "proposals": [{"proposal_id": "P-1", "branch_status": "QUANTIFIED",
                          "model_run_id": "MR-1",
                          "contract_terms": {"contract_id": "FUT-001", "notional": 4000000,
                                             "currency": "CNY", "start": "2026-12-01",
                                             "end": "2027-06-01", "counterparty": "演示期货",
                                             "credit_rating": "AA"}}],
           "model_runs": [{"model_run_id": "MR-1", "validation_status": "CHECKED",
                           "results": {"instrument_fv": 1000, "hedged_pv": -980}}]}
    doc.update(overrides)
    return doc


def issues(report, path):
    return [item["issue"] for item in report if item["path"] == path]


class InputReportTests(unittest.TestCase):
    def test_clean_bundles_produce_no_hard_gaps(self):
        hard, soft = accounting_input_report(case_doc(), derivatives_doc())
        self.assertEqual(hard, [])
        self.assertEqual(soft, [])

    def test_case_outcome_must_be_success(self):
        hard, _ = accounting_input_report(case_doc(outcome="INSUFFICIENT_DATA"), derivatives_doc())
        self.assertIn("CASE_NOT_SUCCESS", issues(hard, "case.outcome"))

    def test_identity_must_be_confirmed(self):
        hard, _ = accounting_input_report(case_doc(identity_status="UNCONFIRMED"), derivatives_doc())
        self.assertIn("ENTITY_NOT_CONFIRMED", issues(hard, "case.identity_status"))

    def test_reconciliation_mismatch_is_rejected(self):
        doc = derivatives_doc()
        doc["exposures"][0]["quantity"] = quantity(120)
        hard, _ = accounting_input_report(case_doc(), doc)
        self.assertIn("RECONCILIATION_MISMATCH", issues(hard, "derivatives.exposures[0].quantity"))

    def test_unreconciled_nonzero_is_rejected(self):
        doc = derivatives_doc()
        doc["exposures"][0]["unreconciled_quantity"] = quantity(5)
        hard, _ = accounting_input_report(case_doc(), doc)
        self.assertIn("UNRECONCILED_NOT_ZERO", issues(hard, "derivatives.exposures[0].unreconciled_quantity"))

    def test_missing_open_quantity_is_rejected(self):
        doc = derivatives_doc()
        del doc["exposures"][0]["open_quantity"]
        hard, _ = accounting_input_report(case_doc(), doc)
        self.assertIn("OPEN_QUANTITY_MISSING", issues(hard, "derivatives.exposures[0].open_quantity"))

    def test_missing_contract_terms_is_rejected(self):
        doc = derivatives_doc()
        del doc["proposals"][0]["contract_terms"]
        hard, _ = accounting_input_report(case_doc(), doc)
        self.assertIn("CONTRACT_TERMS_MISSING", issues(hard, "derivatives.proposals[0].contract_terms"))

    def test_link_and_generation_mismatch_is_rejected(self):
        hard, _ = accounting_input_report(case_doc(), derivatives_doc(case_bundle_id="OTHER"))
        self.assertIn("LINK_MISMATCH", issues(hard, "derivatives.case_bundle_id"))
        hard, _ = accounting_input_report(case_doc(), derivatives_doc(generation_id="gen-2"))
        self.assertIn("GENERATION_MISMATCH", issues(hard, "derivatives.generation_id"))

    def test_branch_and_valuation_issues_are_warnings_only(self):
        doc = derivatives_doc()
        doc["proposals"][0]["branch_status"] = "VALUATION_SUSPENDED"
        doc["model_runs"][0]["validation_status"] = "PENDING"
        doc["model_runs"][0]["results"] = {}
        hard, soft = accounting_input_report(case_doc(), doc)
        self.assertEqual(hard, [])
        self.assertIn("BRANCH_NOT_QUANTIFIED", [item["issue"] for item in soft])
        self.assertIn("MODEL_RUN_NOT_CHECKED", [item["issue"] for item in soft])
        self.assertIn("VALUATION_PENDING_IMPORT", [item["issue"] for item in soft])

    def test_payload_shape(self):
        payload = build_accounting_payload("run-1", case_doc(), derivatives_doc(), {"kind": "DerivReportResult"})
        self.assertEqual(payload["taskId"], "run-1")
        self.assertEqual(payload["case"]["bundle_id"], "CASE-1")
        self.assertEqual(payload["derivatives"]["bundle_id"], "DERIV-1")
        self.assertEqual(payload["report"]["kind"], "DerivReportResult")


class StubTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, body, headers, timeout):
        self.calls.append({"method": method, "url": url, "body": body,
                           "auth": headers.get("Authorization")})
        return self.responses.pop(0)


class ClientTests(unittest.TestCase):
    def test_login_then_import_uses_accountant_token(self):
        transport = StubTransport([
            (200, {"token": "tok-a"}),
            (200, {"bundleId": "HEDGE-1", "relations": []}),
        ])
        client = AccountingClient("http://haa", ("chenke", "pw"), ("wangmin", "pw"), transport=transport)
        status, body = client.import_bundle({"taskId": "run-1"})
        self.assertEqual(status, 200)
        self.assertEqual(body["bundleId"], "HEDGE-1")
        self.assertEqual(transport.calls[0]["url"], "http://haa/api/login")
        self.assertEqual(transport.calls[1]["auth"], "Bearer tok-a")

    def test_expired_token_triggers_single_relogin(self):
        transport = StubTransport([
            (200, {"token": "tok-a"}),
            (401, {"error": "expired"}),
            (200, {"token": "tok-b"}),
            (200, {"ok": True}),
        ])
        client = AccountingClient("http://haa", ("chenke", "pw"), ("wangmin", "pw"), transport=transport)
        status, _ = client.import_bundle({})
        self.assertEqual(status, 200)
        login_count = sum(1 for call in transport.calls if call["url"].endswith("/api/login"))
        self.assertEqual(login_count, 2)

    def test_approve_uses_reviewer_role(self):
        transport = StubTransport([
            (200, {"token": "tok-r"}),
            (200, {"status": "active"}),
        ])
        client = AccountingClient("http://haa", ("chenke", "pw"), ("wangmin", "pw"), transport=transport)
        status, _ = client.relation_action("approve", "H-1", {"decision": "approved"})
        self.assertEqual(status, 200)
        self.assertEqual(transport.calls[1]["url"], "http://haa/api/relations/H-1/approve")
        self.assertEqual(transport.calls[1]["auth"], "Bearer tok-r")

    def test_unknown_action_is_rejected_locally(self):
        client = AccountingClient("http://haa", ("a", "b"), ("r", "b"),
                                  transport=StubTransport([]))
        with self.assertRaises(ValueError):
            client.relation_action("destroy", "H-1")


class FakeRepository:
    def __init__(self):
        self.records = []
        self.accept = True

    def accounting_result(self, task_id, generation_id):
        return None

    def record_accounting_result(self, task_id, generation_id, input_hash, status, **kwargs):
        if not self.accept:
            return None
        record = {"task_id": task_id, "generation_id": generation_id,
                  "accounting_status": status, **kwargs}
        self.records.append(record)
        return record


class RunStub:
    def __init__(self, run_mode="live"):
        self.task_id = "run-1"
        self.generation_id = "gen-1"
        self.input_hash = "hash-1"
        self.run_mode = run_mode


class SubmissionTests(unittest.TestCase):
    def test_input_blocked_without_calling_client(self):
        transport = StubTransport([])
        client = AccountingClient("http://haa", ("a", "b"), ("r", "b"), transport=transport)
        repo = FakeRepository()
        produced = {"CaseAnalysisBundle": case_doc(outcome="INSUFFICIENT_DATA"),
                    "DerivativesBundle": derivatives_doc()}
        record = submit_accounting(repo, client, RunStub(), produced)
        self.assertEqual(record["accounting_status"], "INPUT_BLOCKED")
        self.assertEqual(transport.calls, [])

    def test_successful_import_records_relations(self):
        transport = StubTransport([
            (200, {"token": "tok"}),
            (200, {"bundleId": "HEDGE-run-1-gen-1", "batchId": "batch-1",
                   "status": "READY_FOR_REVIEW",
                   "relations": [{"relationId": "H-CO-EXP-1"}], "gaps": []}),
        ])
        client = AccountingClient("http://haa", ("a", "b"), ("r", "b"), transport=transport)
        repo = FakeRepository()
        produced = {"CaseAnalysisBundle": case_doc(), "DerivativesBundle": derivatives_doc(),
                    "DerivReportResult": {"kind": "DerivReportResult"}}
        record = submit_accounting(repo, client, RunStub(), produced)
        self.assertEqual(record["accounting_status"], "IMPORTED")
        self.assertEqual(record["relation_ids"], ["H-CO-EXP-1"])
        self.assertEqual(record["accounting_bundle_id"], "HEDGE-run-1-gen-1")
        # The three-bundle payload reached the wire unchanged.
        sent = transport.calls[1]["body"]
        self.assertEqual(set(sent.keys()), {"taskId", "case", "derivatives", "report"})

    def test_server_duplicate_rejection_becomes_imported_with_warning(self):
        transport = StubTransport([
            (200, {"token": "tok"}),
            (400, {"error": "敞口已导入"}),
        ])
        client = AccountingClient("http://haa", ("a", "b"), ("r", "b"), transport=transport)
        repo = FakeRepository()
        produced = {"CaseAnalysisBundle": case_doc(), "DerivativesBundle": derivatives_doc()}
        record = submit_accounting(repo, client, RunStub(), produced)
        self.assertEqual(record["accounting_status"], "IMPORTED")
        self.assertIn("DUPLICATE_REJECTED_BY_SERVER", [item["issue"] for item in record["warnings"]])

    def test_unreachable_service_records_unavailable(self):
        transport = StubTransport([(200, {"token": "tok"})])

        def boom(method, url, body, headers, timeout):
            raise ConnectionError("down")

        client = AccountingClient("http://haa", ("a", "b"), ("r", "b"), transport=boom)
        repo = FakeRepository()
        produced = {"CaseAnalysisBundle": case_doc(), "DerivativesBundle": derivatives_doc()}
        record = submit_accounting(repo, client, RunStub(), produced)
        self.assertEqual(record["accounting_status"], "SERVICE_UNAVAILABLE")

    def test_demo_run_keeps_demo_marker(self):
        transport = StubTransport([
            (200, {"token": "tok"}),
            (200, {"bundleId": "H", "relations": [], "gaps": []}),
        ])
        client = AccountingClient("http://haa", ("a", "b"), ("r", "b"), transport=transport)
        repo = FakeRepository()
        produced = {"CaseAnalysisBundle": case_doc(), "DerivativesBundle": derivatives_doc()}
        record = submit_accounting(repo, client, RunStub(run_mode="demo"), produced)
        self.assertTrue(record["demo_only"])

    def test_idempotent_record_is_a_noop(self):
        client = AccountingClient("http://haa", ("a", "b"), ("r", "b"), transport=StubTransport([]))
        repo = FakeRepository()
        repo.accept = False
        produced = {"CaseAnalysisBundle": case_doc(), "DerivativesBundle": derivatives_doc()}
        self.assertIsNone(submit_accounting(repo, client, RunStub(), produced))

    def test_missing_client_is_noop(self):
        self.assertIsNone(submit_accounting(FakeRepository(), None, RunStub(), {}))


if __name__ == "__main__":
    unittest.main()
