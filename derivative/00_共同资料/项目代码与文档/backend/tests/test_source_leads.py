import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.run_core import create_run
from app.source_leads import source_leads_for_run
from app.source_rights import SourceRights, SourceUseDenied, USES, require_source_use


class SourceLeadTests(unittest.TestCase):
    def test_confirmed_pilot_has_metadata_leads_but_no_admitted_content_or_rights(self):
        run = replace(create_run("湖南裕能", task_id="run-1", generation_id="gen-2"),
                      company_name="湖南裕能新能源电池材料股份有限公司",
                      company_id="301358.SZ", identity_status="CONFIRMED",
                      identity_source_id="HYNE-2026-Q3")
        catalog = source_leads_for_run(run)
        self.assertEqual(catalog["generation_id"], "gen-2")
        self.assertEqual(catalog["status"], "MANUAL_LEADS_ONLY")
        self.assertEqual(len(catalog["sources"]), 3)
        self.assertEqual({lead["source_id"] for lead in catalog["sources"]},
                         {"HYNE-2025-ANNUAL", "HYNE-2026-H1", "HYNE-2026-Q3"})
        for lead in catalog["sources"]:
            self.assertEqual(lead["company_id"], "301358.SZ")
            self.assertEqual(lead["record_status"], "MANUALLY_LOCATED_NOT_INGESTED")
            self.assertIsNone(lead["content_hash"])
            self.assertIsNone(lead["snapshot_ref"])
            self.assertEqual(set(lead["permissions"]), USES)
            self.assertEqual(set(lead["permissions"].values()), {"UNKNOWN"})
            for use in USES:
                with self.assertRaises(SourceUseDenied):
                    require_source_use(SourceRights(lead["source_id"], lead["permissions"]), use)

    def test_unconfirmed_or_other_company_does_not_inherit_pilot_leads(self):
        run = create_run("湖南裕能", task_id="run-1", generation_id="gen-1")
        self.assertEqual(source_leads_for_run(run)["sources"], [])
        self.assertEqual(source_leads_for_run(run)["gap_codes"], ["ENTITY_NOT_CONFIRMED"])
        other = replace(run, company_name="其他公司", company_id="OTHER", identity_status="CONFIRMED",
                        identity_source_id="other-identity")
        self.assertEqual(source_leads_for_run(other)["sources"], [])
        self.assertEqual(source_leads_for_run(other)["gap_codes"], ["NO_CURATED_SOURCE_LEADS"])

    def test_demo_mode_keeps_official_leads_out_of_simulation(self):
        run = replace(create_run("湖南裕能", task_id="run-1", generation_id="gen-1", run_mode="demo"),
                      company_id="301358.SZ", identity_status="CONFIRMED",
                      identity_source_id="HYNE-2026-Q3")
        self.assertEqual(source_leads_for_run(run)["sources"], [])
        self.assertIn("DEMO_MODE_SOURCE_LEADS_DISABLED", source_leads_for_run(run)["gap_codes"])


if __name__ == "__main__":
    unittest.main()
