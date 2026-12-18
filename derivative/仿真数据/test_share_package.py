"""Shared archive must contain exactly the audited single-company data."""

import hashlib
import json
import sys
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from build_share_package import HERE as PACKAGE_ROOT, PACKAGE_NAME, build_inventory


class SharePackageTests(unittest.TestCase):
    def test_inventory_has_every_structure_and_all_supplements(self):
        inventory, files = build_inventory()
        self.assertEqual(inventory["structure_count"], 57)
        self.assertEqual(inventory["structural_positive_count"], 57)
        self.assertEqual(inventory["structural_negative_count"], 57)
        self.assertEqual(inventory["supplemental_input_count"], 28)
        self.assertEqual(len(inventory["structures"]), 57)
        self.assertEqual(len(inventory["files"]), len(files))
        for case in inventory["structures"].values():
            self.assertTrue(case["independent_oracle"])

    def test_archive_entries_match_sha256_manifest_without_duplicates(self):
        archive = PACKAGE_ROOT / PACKAGE_NAME
        with zipfile.ZipFile(archive) as package:
            names = package.namelist()
            self.assertEqual(len(names), len(set(names)))
            self.assertIsNone(package.testzip())
            manifest = json.loads(package.read("共享数据包清单.json"))
            current, _ = build_inventory()
            self.assertEqual(manifest, current)
            for name, record in manifest["files"].items():
                with self.subTest(name=name):
                    self.assertEqual(hashlib.sha256(package.read(name)).hexdigest(),
                                     record["sha256"])


if __name__ == "__main__":
    unittest.main()
