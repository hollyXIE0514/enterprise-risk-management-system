import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.run_core import create_run
from app.user_risk_evidence import normalize_user_evidence, packet_from_user_evidence
from app.riskcase_gate import assess_riskcase_gate


def example_payload():
    return {"commodity": "碳酸锂", "commodity_role": "PURCHASE", "period": "当前采购业务",
            "links": [
                {"support_type": "USER_PROVIDED", "statement": "本企业采购碳酸锂"},
                {"support_type": "USER_PROVIDED", "statement": "采购价格上涨增加采购成本"},
                {"support_type": "CONDITIONAL_INFERENCE", "statement": "若合同跟随市价，成本可能上升",
                 "premises": ["若合同跟随市价"], "unknowns": ["合同定价方式未知"]},
                {"support_type": "CONDITIONAL_INFERENCE", "statement": "若无法转嫁成本，现金流可能受压",
                 "premises": ["若无法转嫁成本"], "unknowns": ["转嫁能力未知"]},
            ]}


class UserRiskEvidenceTests(unittest.TestCase):
    def test_normalized_record_has_server_refs_and_uncorroborated_status(self):
        record = normalize_user_evidence(example_payload(), "run-1", "gen-2")
        self.assertEqual(record["verification_status"], "USER_PROVIDED_UNCORROBORATED")
        self.assertEqual(record["links"][0]["reference_id"], "run-1:gen-2:user-risk:1")
        run = replace(create_run("湖南裕能", task_id="run-1", generation_id="gen-2"),
                      company_name="湖南裕能新能源电池材料股份有限公司", company_id="301358.SZ",
                      identity_status="CONFIRMED", identity_source_id="identity-1")
        gate = assess_riskcase_gate(run, None, packet_from_user_evidence(run, record))
        self.assertTrue(gate.eligible)
        self.assertEqual(gate.commodity_link_status, "USER_PROVIDED_UNCORROBORATED")

    def test_user_cannot_claim_public_source_or_supply_reference(self):
        payload = example_payload()
        payload["links"][0]["support_type"] = "DIRECT_SOURCE"
        with self.assertRaises(ValueError):
            normalize_user_evidence(payload, "run-1", "gen-2")
        payload = example_payload()
        payload["links"][0]["reference_id"] = "fake-public-source"
        with self.assertRaises(ValueError):
            normalize_user_evidence(payload, "run-1", "gen-2")

    def test_missing_commodity_or_fourth_link_is_rejected(self):
        payload = example_payload()
        payload["links"].pop()
        with self.assertRaises(ValueError):
            normalize_user_evidence(payload, "run-1", "gen-2")
        payload = example_payload()
        payload["commodity"] = " "
        with self.assertRaises(ValueError):
            normalize_user_evidence(payload, "run-1", "gen-2")


if __name__ == "__main__":
    unittest.main()
