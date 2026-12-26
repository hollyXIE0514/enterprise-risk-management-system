"""审计包恢复业务数据测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import attachments, auth, db, service  # noqa: E402


class RestoreTests(unittest.TestCase):
    def test_preview_and_restore_only_missing_relations(self):
        fd, source_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        fd, target_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        source = db.init(source_path)
        target = db.init(target_path, demo=False, admin_password="demo1234")
        try:
            source_user = auth.authenticate(source, "chenke", "demo1234")
            target_user = auth.authenticate(target, "admin", "demo1234")
            package = service.audit_package(source, "period", source_user)
            preview = service.restore_audit_package(target, package, target_user, apply=False)
            self.assertEqual(preview["summary"]["create"], 5)
            self.assertEqual(target.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 0)
            applied = service.restore_audit_package(target, package, target_user, apply=True)
            self.assertEqual(applied["summary"]["created"], 5)
            self.assertEqual(target.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 5)
            again = service.restore_audit_package(target, package, target_user, apply=False)
            self.assertEqual(again["summary"]["skip"], 5)
        finally:
            source.close()
            target.close()
            os.unlink(source_path)
            os.unlink(target_path)


    def test_restore_includes_tests_entries_and_reserve(self):
        fd, source_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        fd, target_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        source = db.init(source_path)
        target = db.init(target_path, demo=False, admin_password="demo1234")
        try:
            source_user = auth.authenticate(source, "chenke", "demo1234")
            target_user = auth.authenticate(target, "admin", "demo1234")
            service.generate_entries(source, "H-2026-031", source_user)
            service.sync_reserve_ledger(source, "H-2026-031", "2026-12", 1000)
            source.commit()
            package = service.audit_package(source, "period", source_user)
            result = service.restore_audit_package(target, package, target_user, apply=True)
            self.assertGreaterEqual(result["summary"]["tests"], 1)
            self.assertGreaterEqual(result["summary"]["entries"], 1)
            self.assertGreaterEqual(result["summary"]["reserveRows"], 1)
            self.assertEqual(target.execute("SELECT COUNT(*) FROM journal_entry").fetchone()[0], 1)
            self.assertEqual(target.execute("SELECT COUNT(*) FROM reserve_ledger").fetchone()[0], 1)
        finally:
            source.close()
            target.close()
            os.unlink(source_path)
            os.unlink(target_path)

    def test_restore_includes_attachments_and_approvals(self):
        fd, source_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        fd, target_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        source = db.init(source_path)
        target = db.init(target_path, demo=False, admin_password="demo1234")
        try:
            source_user = auth.authenticate(source, "chenke", "demo1234")
            target_user = auth.authenticate(target, "admin", "demo1234")
            attachments.add(source, "relation", "H-2026-031", "memo.txt", "text/plain",
                            "aGVsbG8=", source_user, "memo")
            source.execute(
                """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment, version)
                   VALUES ('AP-RESTORE-TEST', 'relation', 'H-2026-031', 1, 'chenke', 'approved', '测试审批', 1)"""
            )
            source.commit()
            package = service.audit_package(source, "period", source_user)
            result = service.restore_audit_package(target, package, target_user, apply=True)
            self.assertEqual(result["summary"]["attachments"], 1)
            self.assertEqual(result["summary"]["approvals"], 1)
            row = target.execute("SELECT data FROM attachment WHERE object_id = 'H-2026-031'").fetchone()
            self.assertEqual(bytes(row["data"]), b"hello")
            self.assertIsNotNone(target.execute(
                "SELECT 1 FROM approval WHERE id = 'AP-RESTORE-TEST'"
            ).fetchone())
        finally:
            source.close()
            target.close()
            os.unlink(source_path)
            os.unlink(target_path)

    def test_restore_selected_relations_only(self):
        fd, source_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        fd, target_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        source = db.init(source_path)
        target = db.init(target_path, demo=False, admin_password="demo1234")
        try:
            source_user = auth.authenticate(source, "chenke", "demo1234")
            target_user = auth.authenticate(target, "admin", "demo1234")
            package = service.audit_package(source, "period", source_user)
            result = service.restore_audit_package(target, package, target_user, apply=True,
                                                   relation_ids=["H-2026-031"])
            self.assertEqual(result["summary"]["created"], 1)
            self.assertEqual(target.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 1)
        finally:
            source.close()
            target.close()
            os.unlink(source_path)
            os.unlink(target_path)

    def test_preview_reports_differences_for_existing_relation(self):
        fd, source_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        fd, target_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        source = db.init(source_path)
        target = db.init(target_path, demo=False, admin_password="demo1234")
        try:
            source_user = auth.authenticate(source, "chenke", "demo1234")
            target_user = auth.authenticate(target, "admin", "demo1234")
            package = service.audit_package(source, "period", source_user)
            service.restore_audit_package(target, package, target_user, apply=True)
            target.execute("UPDATE hedge_relation SET name = '已修改的名称' WHERE id = 'H-2026-031'")
            target.commit()
            preview = service.restore_audit_package(target, package, target_user, apply=False)
            item = next(x for x in preview["items"] if x["relationId"] == "H-2026-031")
            self.assertTrue(item["differences"])
            self.assertTrue(any(d["field"] == "name" for d in item["differences"]))
        finally:
            source.close()
            target.close()
            os.unlink(source_path)
            os.unlink(target_path)


if __name__ == "__main__":
    unittest.main()
