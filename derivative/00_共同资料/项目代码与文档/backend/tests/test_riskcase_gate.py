import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.run_core import create_run
from app.sources import FixtureSource
from app.riskcase_gate import RiskEvidencePacket, RiskLink, assess_riskcase_gate


class RiskCaseGateTests(unittest.TestCase):
    def test_confirmed_identity_alone_does_not_release_commodity_path(self):
        run = replace(create_run("湖南裕能新能源电池材料股份有限公司",
                                 task_id="run-1", generation_id="gen-1"),
                      company_id="301358.SZ", identity_status="CONFIRMED",
                      identity_source_id="HYNE-2026-Q3")
        gate = assess_riskcase_gate(run, None)
        self.assertEqual(gate.identity_status, "CONFIRMED")
        self.assertEqual(gate.reference_ids, ("HYNE-2026-Q3",))
        self.assertFalse(gate.eligible)
        self.assertNotIn("ENTITY_NOT_CONFIRMED", gate.gap_codes)
        self.assertIn("COMMODITY_LINK_NOT_VERIFIED", gate.gap_codes)

    def test_conflicting_packet_cannot_override_confirmed_subject(self):
        run = replace(create_run("湖南裕能新能源电池材料股份有限公司",
                                 task_id="run-1", generation_id="gen-1"),
                      company_id="301358.SZ", identity_status="CONFIRMED")
        packet = RiskEvidencePacket("湖南裕能新能源电池材料股份有限公司", "other",
                                    True, "碳酸锂", "PURCHASE",
                                    (RiskLink("DIRECT_SOURCE", ("S7",)),) * 4)
        gate = assess_riskcase_gate(run, None, packet)
        self.assertFalse(gate.eligible)
        self.assertIn("ENTITY_NOT_CONFIRMED", gate.gap_codes)

    def test_no_source_blocks_enterprise_risk_path(self):
        run = create_run("牧原股份", task_id="run-1", generation_id="gen-1")
        gate = assess_riskcase_gate(run, None)
        self.assertFalse(gate.eligible)
        self.assertEqual(gate.identity_status, "UNCONFIRMED")
        self.assertEqual(gate.commodity_link_status, "UNKNOWN")
        self.assertIn("NO_AUTHORIZED_SOURCE", gate.gap_codes)
        self.assertEqual(gate.reference_ids, ())

    def test_demo_quantity_is_not_enterprise_evidence(self):
        run = create_run("湖南裕能", task_id="run-1", generation_id="gen-1", run_mode="demo")
        gate = assess_riskcase_gate(run, FixtureSource().load("湖南裕能"))
        self.assertFalse(gate.eligible)
        self.assertEqual(gate.assessment_mode, "DEMO_ONLY")
        self.assertEqual(gate.commodity_link_status, "UNKNOWN")
        self.assertIn("DEMO_ASSUMPTION_NOT_EVIDENCE", gate.gap_codes)
        self.assertEqual(gate.reference_ids, ("mvp-fixture-v1",))
        self.assertNotIn("2000", str(gate))

    def test_industry_label_without_specific_commodity_link_is_blocked(self):
        run = create_run("示例企业", task_id="run-1", generation_id="gen-1")
        packet = RiskEvidencePacket(
            company_name="示例企业", company_id="example-001", identity_confirmed=True,
            commodity="锂电行业", commodity_role=None,
            links=(RiskLink("UNKNOWN"),) * 4,
        )
        gate = assess_riskcase_gate(run, None, packet)
        self.assertFalse(gate.eligible)
        self.assertIn("COMMODITY_LINK_NOT_VERIFIED", gate.gap_codes)

    def test_specific_business_evidence_and_bounded_inferences_pass_gate(self):
        run = replace(create_run("示例企业", task_id="run-1", generation_id="gen-1"),
                      company_id="example-001", identity_status="CONFIRMED", identity_source_id="identity-1")
        conditional = RiskLink("CONDITIONAL_INFERENCE",
                               premises=("若合同价格随商品价格变化",),
                               unknowns=("实际合同定价与已有对冲未知",))
        packet = RiskEvidencePacket(
            company_name="示例企业", company_id="example-001", identity_confirmed=True,
            commodity="碳酸锂", commodity_role="PURCHASE",
            links=(RiskLink("DIRECT_SOURCE", reference_ids=("source-1",)),
                   conditional, conditional, conditional),
        )
        gate = assess_riskcase_gate(run, None, packet)
        self.assertTrue(gate.eligible)
        self.assertEqual(gate.reference_ids, ("identity-1", "source-1"))
        self.assertEqual(gate.risk_path_status, "CONDITIONAL")

    def test_conditional_impact_without_unknowns_is_blocked(self):
        run = create_run("示例企业", task_id="run-1", generation_id="gen-1")
        conditional = RiskLink("CONDITIONAL_INFERENCE", premises=("若价格传导",),
                               unknowns=("合同条款未知",))
        packet = RiskEvidencePacket(
            company_name="示例企业", company_id="example-001", identity_confirmed=True,
            commodity="碳酸锂", commodity_role="PURCHASE",
            links=(RiskLink("DIRECT_SOURCE", reference_ids=("source-1",)),
                   conditional, conditional,
                   RiskLink("CONDITIONAL_INFERENCE", premises=("若现金流受影响",))),
        )
        gate = assess_riskcase_gate(run, None, packet)
        self.assertFalse(gate.eligible)
        self.assertIn("RISK_PATH_NOT_ASSESSED", gate.gap_codes)

    def test_direct_evidence_for_all_four_links_has_direct_scope(self):
        run = replace(create_run("示例企业", task_id="run-1", generation_id="gen-1"),
                      company_id="example-001", identity_status="CONFIRMED", identity_source_id="identity-1")
        packet = RiskEvidencePacket(
            company_name="示例企业", company_id="example-001", identity_confirmed=True,
            commodity="碳酸锂", commodity_role="PURCHASE",
            links=tuple(RiskLink("DIRECT_SOURCE", reference_ids=(f"source-{index}",))
                        for index in range(1, 5)),
        )
        gate = assess_riskcase_gate(run, None, packet)
        self.assertTrue(gate.eligible)
        self.assertEqual(gate.risk_path_status, "DIRECT")
        self.assertEqual(gate.reference_ids, ("identity-1", "source-1", "source-2", "source-3", "source-4"))

    def test_packet_cannot_self_confirm_identity(self):
        run = create_run("示例企业", task_id="run-1", generation_id="gen-1")
        packet = RiskEvidencePacket("示例企业", "example-001", True, "碳酸锂", "PURCHASE",
                                    (RiskLink("USER_PROVIDED", ("user-1",)),) * 4)
        gate = assess_riskcase_gate(run, None, packet)
        self.assertFalse(gate.eligible)
        self.assertIn("ENTITY_NOT_CONFIRMED", gate.gap_codes)


if __name__ == "__main__":
    unittest.main()
