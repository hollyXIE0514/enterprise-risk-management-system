"""期间/集团审计包测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
import io
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402


class AuditPackageTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_period_package_contains_relationships_and_checks(self):
        package = service.audit_package(self.conn, "period")
        self.assertEqual(package["scope"], "period")
        self.assertEqual(package["period"], "2026-12")
        self.assertTrue(package["packageHash"])
        self.assertTrue(package["auditIntegrity"]["ok"])
        self.assertGreater(len(package["relations"]), 0)
        self.assertIn("relation", package["relations"][0])
        self.assertIn("disclosure", package)
        self.assertIn("closing", package)

    def test_audit_zip_contains_manifest_and_files(self):
        payload = service.audit_zip(self.conn, "period")
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            names = zf.namelist()
            self.assertIn("manifest.json", names)
            self.assertIn("period-audit.json", names)
            self.assertIn("README.txt", names)
            manifest = json.loads(zf.read("manifest.json"))
            self.assertTrue(manifest["packageHash"])
            self.assertTrue(any(n.endswith(".xlsx") for n in names))

    def test_relation_audit_zip_contains_memo(self):
        payload = service.audit_zip(self.conn, relation_id="H-2026-031")
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            names = zf.namelist()
            self.assertIn("audit-package-H-2026-031.json", names)
            self.assertTrue(any(n.endswith("-memo.md") for n in names))
            self.assertTrue(any(n.endswith("-memo.docx") for n in names))

    def test_verify_audit_package_and_tamper_detection(self):
        package = service.audit_package(self.conn, "period")
        self.assertTrue(service.verify_audit_package(package)["ok"])
        package["period"] = "1999-01"
        self.assertFalse(service.verify_audit_package(package)["ok"])

    def test_verify_audit_zip_and_upload(self):
        payload = service.audit_zip(self.conn, "period")
        result = service.verify_audit_zip(payload)
        self.assertTrue(result["ok"], result["message"])
        self.assertTrue(service.verify_audit_upload(payload)["ok"])
        package = json.dumps(service.audit_package(self.conn, "period"), ensure_ascii=False).encode("utf-8")
        self.assertTrue(service.verify_audit_upload(package)["ok"])

    def test_hash_registry_and_registered_verification(self):
        package = service.audit_package(self.conn, "period")
        self.assertFalse(service.verify_audit_package(package, self.conn)["ok"])
        record = service.register_audit_package(self.conn, package, "period",
                                                {"name": "陈可", "role": "admin"}, "period-audit.zip")
        self.assertTrue(record["id"].startswith("APR-"))
        result = service.verify_audit_package(package, self.conn)
        self.assertTrue(result["ok"])
        self.assertEqual(result["registryMatches"], 1)
        again = service.register_audit_package(self.conn, package, "period",
                                                {"name": "陈可", "role": "admin"}, "period-audit.zip")
        self.assertTrue(again["alreadyRegistered"])
        self.assertEqual(len(service.audit_registry(self.conn)), 1)

    def test_import_audit_package_archive(self):
        user = {"name": "陈可", "role": "admin"}
        payload = service.audit_zip(self.conn, "period", user)
        result = service.import_audit_package(self.conn, payload, "period-audit.zip", user)
        self.assertTrue(result["verified"])
        self.assertFalse(result["duplicate"])
        self.assertTrue(result["archiveId"].startswith("AA-"))
        self.assertEqual(len(service.audit_archives(self.conn)), 1)
        again = service.import_audit_package(self.conn, payload, "period-audit.zip", user)
        self.assertTrue(again["duplicate"])
        archive = service.get_audit_archive(self.conn, result["archiveId"])
        self.assertTrue(archive["package"]["packageHash"])

    def test_import_rejects_tampered_package(self):
        package = service.audit_package(self.conn, "period")
        package["period"] = "1999-01"
        with self.assertRaises(ValueError):
            service.import_audit_package(self.conn, json.dumps(package, ensure_ascii=False).encode("utf-8"),
                                          "tampered.json", {"name": "陈可", "role": "admin"})

    def test_entity_split_zip_contains_entity_packages(self):
        payload = service.audit_zip_by_entity(self.conn, "group")
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            names = zf.namelist()
            self.assertIn("group-audit.json", names)
            self.assertIn("manifest.json", names)
            self.assertTrue(any(n.startswith("entities/") and n.endswith("/audit.json") for n in names))
            manifest = json.loads(zf.read("manifest.json"))
            self.assertGreaterEqual(len(manifest["entities"]), 2)
            entity_file = manifest["entities"][0]["file"]
            package = json.loads(zf.read(entity_file))
            self.assertTrue(service.verify_audit_package(package)["ok"])

    def test_group_package_contains_consolidation(self):
        package = service.audit_package(self.conn, "group")
        self.assertEqual(package["scope"], "group")
        self.assertIn("consolidation", package)
        self.assertIn("eliminations", package)
        self.assertIn("suggestions", package)


if __name__ == "__main__":
    unittest.main()
