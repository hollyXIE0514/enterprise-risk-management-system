import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.sources import FixtureSource, SourceUnavailable  # noqa: E402


class SourceAdapterTests(unittest.TestCase):
    def test_fixture_fields_are_marked_demo(self):
        result = FixtureSource().load("湖南裕能")
        self.assertEqual(result.company_name, "湖南裕能")
        self.assertEqual(result.quantity.source_type, "DEMO_ASSUMPTION")
        self.assertEqual(result.quantity.field_status, "UNKNOWN")
        self.assertTrue(result.demo_only)

    def test_fixture_rejects_other_companies(self):
        with self.assertRaises(SourceUnavailable):
            FixtureSource().load("牧原股份")

    def test_live_source_is_not_silently_replaced_by_fixture(self):
        with self.assertRaises(SourceUnavailable):
            FixtureSource().load("湖南裕能", mode="live")


if __name__ == "__main__":
    unittest.main()
