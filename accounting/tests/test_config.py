"""部署配置测试。"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import app  # noqa: E402


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            config = app.env_config()
        self.assertEqual(config["host"], "127.0.0.1")
        self.assertEqual(config["port"], 8787)

    def test_env_override(self):
        with mock.patch.dict(os.environ, {"HAA_HOST": "0.0.0.0", "HAA_PORT": "9000", "HAA_DB": "/tmp/x.db"}):
            config = app.env_config()
        self.assertEqual(config["host"], "0.0.0.0")
        self.assertEqual(config["port"], 9000)
        self.assertEqual(config["db"], "/tmp/x.db")


if __name__ == "__main__":
    unittest.main()
