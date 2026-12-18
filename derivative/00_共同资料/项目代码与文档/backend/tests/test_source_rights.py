import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.source_rights import SourceRights, SourceUseDenied, require_source_use


class SourceRightsTests(unittest.TestCase):
    def test_missing_or_unknown_permission_blocks_automated_fetch(self):
        for permissions in ({}, {"AUTOMATED_FETCH": "UNKNOWN"}):
            with self.subTest(permissions=permissions):
                with self.assertRaises(SourceUseDenied):
                    require_source_use(SourceRights("S7", permissions), "AUTOMATED_FETCH")

    def test_one_grant_does_not_authorize_other_uses(self):
        rights = SourceRights("S7", {"AUTOMATED_FETCH": "ALLOWED"})
        require_source_use(rights, "AUTOMATED_FETCH")
        for use in ("RAW_RETENTION", "MODEL_TRANSFER", "REPORT_EXPORT"):
            with self.subTest(use=use), self.assertRaises(SourceUseDenied):
                require_source_use(rights, use)

    def test_denied_permission_blocks_use(self):
        with self.assertRaises(SourceUseDenied):
            require_source_use(SourceRights("S7", {"REPORT_EXPORT": "DENIED"}), "REPORT_EXPORT")

    def test_invalid_use_cannot_be_granted_by_metadata(self):
        rights = SourceRights("S7", {"BULK_EXPORT": "ALLOWED"})
        with self.assertRaises(ValueError):
            require_source_use(rights, "BULK_EXPORT")

    def test_invalid_status_cannot_be_treated_as_allowed(self):
        with self.assertRaises(ValueError):
            require_source_use(SourceRights("S7", {"MODEL_TRANSFER": "YES"}), "MODEL_TRANSFER")


if __name__ == "__main__":
    unittest.main()
