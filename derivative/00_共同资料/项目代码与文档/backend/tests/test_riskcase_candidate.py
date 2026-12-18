import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.run_core import create_run
from app.user_risk_evidence import normalize_user_evidence
from app.riskcase_candidate import build_riskcase_candidate
from test_user_risk_evidence import example_payload


def confirmed_run():
    return replace(create_run("湖南裕能", task_id="run-1", generation_id="gen-2"),
                   company_name="湖南裕能新能源电池材料股份有限公司", company_id="301358.SZ",
                   identity_status="CONFIRMED", identity_source_id="identity-1", input_hash="hash-2")


def current_record():
    record = normalize_user_evidence(example_payload(), "run-1", "gen-2")
    record.update(company_id="301358.SZ", company_name="湖南裕能新能源电池材料股份有限公司",
                  input_hash="hash-2")
    return record


class RiskCaseCandidateTests(unittest.TestCase):
    def test_user_path_is_structural_candidate_with_per_link_provenance(self):
        candidate = build_riskcase_candidate(confirmed_run(), current_record())
        self.assertEqual(candidate["schema_version"], "riskcase-candidate.v1")
        self.assertEqual(candidate["status"], "STRUCTURAL_COMPLETE_UNREVIEWED")
        self.assertEqual(candidate["commodity"], "碳酸锂")
        self.assertEqual(len(candidate["links"]), 4)
        first = candidate["links"][0]
        self.assertEqual(first["subject_company_id"], "301358.SZ")
        self.assertEqual(first["period"], "当前采购业务")
        self.assertEqual(first["source_type"], "USER_PROVIDED")
        self.assertEqual(first["verification_status"], "USER_PROVIDED_UNCORROBORATED")
        self.assertEqual(first["allowed_claim_scope"], "USER_ASSERTION_ONLY")
        self.assertEqual(candidate["links"][3]["allowed_claim_scope"], "CONDITIONAL_ONLY")
        self.assertEqual(candidate["verified_fact_cards"], [])
        self.assertEqual(candidate["gap_codes"], [])

    def test_stale_hash_or_wrong_company_is_rejected(self):
        record = current_record()
        record["input_hash"] = "old-hash"
        with self.assertRaisesRegex(ValueError, "RISKCASE_INPUT_MISMATCH"):
            build_riskcase_candidate(confirmed_run(), record)
        record = current_record()
        record["company_id"] = "other"
        with self.assertRaisesRegex(ValueError, "RISKCASE_INPUT_MISMATCH"):
            build_riskcase_candidate(confirmed_run(), record)

    def test_unconfirmed_identity_or_forged_link_reference_is_rejected(self):
        run = replace(confirmed_run(), identity_status="UNCONFIRMED")
        with self.assertRaisesRegex(ValueError, "ENTITY_NOT_CONFIRMED"):
            build_riskcase_candidate(run, current_record())
        record = current_record()
        record["links"][0]["reference_id"] = "public-source-fake"
        with self.assertRaisesRegex(ValueError, "RISKCASE_REFERENCE_MISMATCH"):
            build_riskcase_candidate(confirmed_run(), record)


if __name__ == "__main__":
    unittest.main()
