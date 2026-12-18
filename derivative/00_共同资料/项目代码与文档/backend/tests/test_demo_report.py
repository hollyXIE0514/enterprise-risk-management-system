import sys
import unittest
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.demo_report import build_demo_preview
from app.run_core import create_run, resolve_identity
from app.identity import candidates_for_name
from app.sources import FixtureSource


class DemoReportTests(unittest.TestCase):
    def setUp(self):
        run = create_run("湖南裕能", task_id="run-demo", generation_id="gen-1", run_mode="demo")
        self.run = resolve_identity(run, candidates_for_name(run.company_name))
        self.checkpoint = {"task_id": "run-demo", "generation_id": "gen-1",
                           "input_hash": self.run.input_hash, "demo_only": True,
                           "quantity": asdict(FixtureSource().load("湖南裕能").quantity)}

    def test_preview_has_twelve_labeled_chapters_and_traceable_scenario_path(self):
        preview = build_demo_preview(self.run, self.checkpoint)
        self.assertEqual(preview["report_type"], "DEMO_QUALITATIVE_PREVIEW")
        self.assertEqual(preview["status"], "PREVIEW_ONLY")
        self.assertEqual(preview["generation_id"], "gen-1")
        self.assertEqual(preview["input_hash"], self.run.input_hash)
        self.assertEqual(len(preview["risk_path"]), 4)
        self.assertEqual(len(preview["chapters"]), 12)
        self.assertEqual([chapter["number"] for chapter in preview["chapters"]], list(range(1, 13)))
        self.assertTrue(all(chapter["label"] == "模拟情景，非企业事实" and chapter["paragraphs"]
                            for chapter in preview["chapters"]))
        self.assertEqual(preview["scenario_quantity"]["source_type"], "DEMO_ASSUMPTION")
        self.assertEqual(preview["scenario_quantity"]["reference_id"], "mvp-fixture-v1")
        self.assertEqual(preview["verified_fact_cards"], [])
        self.assertEqual(preview["model_runs"], [])
        self.assertEqual(preview["validation"]["status"], "PASS")
        self.assertEqual({claim["claim_id"] for claim in preview["claims"]},
                         {claim_id for chapter in preview["chapters"] for claim_id in chapter["claim_ids"]})
        self.assertEqual({item["source_id"] for item in preview["synthetic_sources"]},
                         {"mvp-fixture-v1", "demo-scenario-v1"})
        self.assertTrue(all(claim["reference_ids"] == ["demo-scenario-v1"]
                            for claim in preview["claims"] if claim["claim_id"].startswith("DEMO-PATH-")))
        self.assertEqual(next(claim for claim in preview["claims"] if claim["claim_id"] == "DEMO-QUANTITY")
                         ["reference_ids"], ["mvp-fixture-v1"])
        self.assertTrue(all(item["reference_ids"] == ["demo-scenario-v1"]
                            for item in preview["risk_path"]))
        self.assertNotIn("已核实", str(preview))

    def test_live_or_mismatched_checkpoint_cannot_generate_preview(self):
        live = create_run("湖南裕能", task_id="run-demo", generation_id="gen-1")
        with self.assertRaisesRegex(ValueError, "DEMO_MODE_REQUIRED"):
            build_demo_preview(live, self.checkpoint)
        for field, value in (("generation_id", "gen-old"), ("input_hash", "old"),
                             ("demo_only", False)):
            with self.subTest(field=field):
                altered = {**self.checkpoint, field: value}
                with self.assertRaises(ValueError):
                    build_demo_preview(self.run, altered)

    def test_unlabeled_or_public_quantity_is_rejected(self):
        for field, value in (("source_type", "PUBLIC_SOURCE"), ("field_status", "PUBLIC_CORROBORATED"),
                             ("reference_id", "")):
            with self.subTest(field=field):
                altered = {**self.checkpoint, "quantity": {**self.checkpoint["quantity"], field: value}}
                with self.assertRaisesRegex(ValueError, "INVALID_DEMO_QUANTITY"):
                    build_demo_preview(self.run, altered)


if __name__ == "__main__":
    unittest.main()
