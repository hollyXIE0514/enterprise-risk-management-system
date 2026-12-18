import sys
import unittest
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.provenance import FieldValue
from app.snapshot_store import SourceSnapshotStore
from app.sources import FixtureSource


class SourceSnapshotStoreTests(unittest.TestCase):
    def setUp(self):
        self.project_root = Path(__file__).resolve().parents[2]
        self.store = SourceSnapshotStore(self.project_root / "runtime" / "source-snapshot-tests")
        self.task_id = f"test-{uuid4().hex}"
        self.generation_id = "gen-1"

    def track(self, ref):
        self.addCleanup((self.project_root / ref.relative_path).unlink, missing_ok=True)

    def test_demo_checkpoint_is_immutable_and_hash_verified(self):
        source = FixtureSource().load("湖南裕能")
        ref = self.store.write_demo(self.task_id, self.generation_id, source)
        self.track(ref)
        self.assertTrue(self.store.verify(ref))
        self.assertEqual(self.store.write_demo(self.task_id, self.generation_id, source), ref)
        different = replace(source, quantity=FieldValue(1, "吨/月", "DEMO_ASSUMPTION",
                                                         "UNKNOWN", "different"))
        with self.assertRaises(ValueError):
            self.store.write_demo(self.task_id, self.generation_id, different)
        self.assertTrue(self.store.verify(ref))

    def test_audit_reports_orphan_and_corrupt_reference_without_deleting(self):
        ref = self.store.write_demo(self.task_id, self.generation_id, FixtureSource().load("湖南裕能"))
        self.track(ref)
        self.assertIn(ref.relative_path, self.store.audit([]).unreferenced)
        path = self.project_root / ref.relative_path
        path.write_bytes(b"changed")
        audit = self.store.audit([ref])
        self.assertIn(ref.relative_path, audit.corrupt)
        self.assertTrue(path.exists())
        path.unlink()
        self.assertIn(ref.relative_path, self.store.audit([ref]).missing)

    def test_path_escape_is_rejected(self):
        with self.assertRaises(ValueError):
            self.store.write_demo("../outside", self.generation_id, FixtureSource().load("湖南裕能"))


if __name__ == "__main__":
    unittest.main()
