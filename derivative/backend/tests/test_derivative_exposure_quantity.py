"""Dimensionless partition checks; no enterprise or market observations."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.exposure_quantity import partition_unfixed_quantity


class QuantityPartitionTests(unittest.TestCase):
    def test_locked_part_is_excluded_without_claiming_net_exposure(self):
        result = partition_unfixed_quantity(100, 60, total_unit="unit", locked_unit="unit")
        self.assertEqual(result.status, "DETERMINED")
        self.assertEqual(result.unfixed_quantity, 40)
        self.assertEqual(result.unit, "unit")
        self.assertEqual(result.gap_codes, ())

    def test_unknown_is_a_gap_and_never_becomes_zero(self):
        result = partition_unfixed_quantity(None, 0, total_unit=None, locked_unit="unit")
        self.assertEqual(result.status, "INPUT_GAP")
        self.assertIsNone(result.unfixed_quantity)
        self.assertIn("TOTAL_QUANTITY_UNKNOWN", result.gap_codes)

    def test_locked_quantity_unknown_is_a_gap(self):
        result = partition_unfixed_quantity(100, None, total_unit="unit", locked_unit=None)
        self.assertEqual(result.status, "INPUT_GAP")
        self.assertIsNone(result.unfixed_quantity)
        self.assertIn("LOCKED_QUANTITY_UNKNOWN", result.gap_codes)

    def test_blank_unit_is_a_gap(self):
        result = partition_unfixed_quantity(100, 60, total_unit=" ", locked_unit="unit")
        self.assertEqual(result.status, "INPUT_GAP")
        self.assertIsNone(result.unfixed_quantity)
        self.assertIn("UNIT_UNKNOWN", result.gap_codes)

    def test_invalid_partition_and_unit_mismatch_are_rejected(self):
        cases = ((-1, 0, "unit", "unit"),
                 (100, 101, "unit", "unit"),
                 (100, 60, "unit", "other"),
                 (True, 0, "unit", "unit"))
        for total, locked, total_unit, locked_unit in cases:
            with self.subTest(total=total, locked=locked), self.assertRaises(ValueError):
                partition_unfixed_quantity(total, locked,
                                           total_unit=total_unit,
                                           locked_unit=locked_unit)


if __name__ == "__main__":
    unittest.main()
