"""The synthetic four-step case is reusable without rendering a report."""

import sys
import unittest
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.demo_case import build_demo_case
from app.identity import candidates_for_name
from app.run_core import create_run, resolve_identity
from app.sources import FixtureSource


class DemoCaseTests(unittest.TestCase):
    def setUp(self):
        run = create_run("湖南裕能", task_id="run-demo", generation_id="gen-1", run_mode="demo")
        self.run = resolve_identity(run, candidates_for_name(run.company_name))
        self.checkpoint = {"task_id": self.run.task_id, "generation_id": self.run.generation_id,
                           "input_hash": self.run.input_hash, "demo_only": True,
                           "quantity": asdict(FixtureSource().load(self.run.company_name).quantity)}

    def test_case_keeps_scenario_and_quantity_sources_separate(self):
        case = build_demo_case(self.run, self.checkpoint)
        self.assertEqual(case["schema_version"], "demo-case.v1")
        self.assertEqual(case["generation_id"], "gen-1")
        self.assertEqual(case["input_hash"], self.run.input_hash)
        self.assertEqual(len(case["risk_path"]), 4)
        self.assertEqual([step["step"] for step in case["risk_path"]], [1, 2, 3, 4])
        self.assertEqual(case["risk_path"][0]["support_type"], "DEMO_ASSUMPTION")
        self.assertTrue(all(step["reference_ids"] == ["demo-scenario-v1"]
                            for step in case["risk_path"]))
        self.assertEqual(case["scenario_quantity"]["reference_id"], "mvp-fixture-v1")
        self.assertEqual({source["source_id"] for source in case["synthetic_sources"]},
                         {"demo-scenario-v1", "mvp-fixture-v1"})
        self.assertEqual(case["verified_fact_cards"], [])

    def test_case_rejects_live_and_stale_inputs(self):
        live = create_run("湖南裕能", task_id="run-demo", generation_id="gen-1")
        with self.assertRaisesRegex(ValueError, "DEMO_MODE_REQUIRED"):
            build_demo_case(live, self.checkpoint)
        with self.assertRaisesRegex(ValueError, "DEMO_CHECKPOINT_MISMATCH"):
            build_demo_case(self.run, {**self.checkpoint, "generation_id": "gen-old"})
        with self.assertRaisesRegex(ValueError, "INVALID_DEMO_QUANTITY"):
            build_demo_case(self.run, {**self.checkpoint, "quantity": {
                **self.checkpoint["quantity"], "source_type": "PUBLIC_SOURCE"}})


if __name__ == "__main__":
    unittest.main()
