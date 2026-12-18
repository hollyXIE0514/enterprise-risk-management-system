"""独立运行模式测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, bundles, db, mode, service  # noqa: E402

PACKAGE = ROOT / "examples/upstream-package.synthetic.json"


class ModeTests(unittest.TestCase):
    def setUp(self):
        mode.clear_override()
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        mode.clear_override()
        self.conn.close()
        os.unlink(self.path)

    def test_default_standalone(self):
        self.assertEqual(mode.current(), "standalone")

    def test_standalone_blocks_market_refresh(self):
        with self.assertRaises(ValueError):
            service.refresh_market(self.conn, self.user)

    def test_standalone_blocks_bundle_import(self):
        import json
        from copy import deepcopy

        with self.assertRaises(ValueError):
            bundles.import_package(self.conn, json.loads(PACKAGE.read_text()), self.user)

    def test_admin_can_switch_and_persist(self):
        admin = auth.authenticate(self.conn, "admin", "demo1234")
        self.assertEqual(mode.current(), "standalone")
        mode.set_mode(self.conn, "connected", admin)
        self.assertEqual(mode.current(), "connected")
        mode.clear_override()
        self.assertEqual(mode.apply_db_setting(self.conn), "connected")
        self.assertEqual(mode.current(), "connected")

    def test_non_admin_cannot_switch(self):
        with self.assertRaises(PermissionError):
            mode.set_mode(self.conn, "connected", self.user)

    def test_invalid_mode_rejected(self):
        admin = auth.authenticate(self.conn, "admin", "demo1234")
        with self.assertRaises(ValueError):
            mode.set_mode(self.conn, "invalid", admin)

    def test_bootstrap_reports_mode(self):
        data = service.bootstrap(self.conn, self.user)
        self.assertEqual(data["mode"], "standalone")


if __name__ == "__main__":
    unittest.main()
