import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.run_core import (  # noqa: E402
    StaleGeneration,
    create_run,
    replace_input,
    submit_stage,
)


class RunCoreTests(unittest.TestCase):
    def test_create_run_starts_with_company_name_only(self):
        run = create_run("湖南裕能", task_id="run-1", generation_id="gen-1")
        self.assertEqual(run.company_name, "湖南裕能")
        self.assertEqual(run.status, "CREATED")
        self.assertEqual(run.report_status, "NOT_GENERATED")
        self.assertEqual(run.input_version, 1)
        self.assertEqual(len(run.input_hash), 64)

    def test_replacing_input_supersedes_prior_generation(self):
        run = create_run("湖南裕能", task_id="run-1", generation_id="gen-1")
        changed = replace_input(run, {"company_name": "湖南裕能", "as_of": "2026-10-30"}, "gen-2")
        self.assertEqual(changed.generation_id, "gen-2")
        self.assertEqual(changed.input_version, 2)
        self.assertNotEqual(changed.input_hash, run.input_hash)
        self.assertEqual(changed.status, "CREATED")
        self.assertEqual(changed.report_status, "NOT_GENERATED")

    def test_old_generation_cannot_submit_stage(self):
        run = create_run("湖南裕能", task_id="run-1", generation_id="gen-1")
        changed = replace_input(run, {"company_name": "湖南裕能", "as_of": "2026-10-30"}, "gen-2")
        with self.assertRaises(StaleGeneration):
            submit_stage(changed, "gen-1", run.input_hash, "RESEARCHING")

    def test_current_generation_can_advance_and_cannot_skip(self):
        run = create_run("湖南裕能", task_id="run-1", generation_id="gen-1")
        researching = submit_stage(run, "gen-1", run.input_hash, "RESEARCHING")
        self.assertEqual(researching.status, "RESEARCHING")
        with self.assertRaises(ValueError):
            submit_stage(researching, "gen-1", run.input_hash, "REPORT_READY")


if __name__ == "__main__":
    unittest.main()
