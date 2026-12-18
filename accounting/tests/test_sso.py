"""SSO 预留接口测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, sso  # noqa: E402

CLEAR = {"HAA_OIDC_ISSUER": "", "HAA_OIDC_CLIENT_ID": "", "HAA_OIDC_REDIRECT_URI": ""}
ENABLED = {
    "HAA_OIDC_ISSUER": "https://idp.example.com",
    "HAA_OIDC_CLIENT_ID": "haa-client",
    "HAA_OIDC_REDIRECT_URI": "https://haa.example.com/sso/callback",
}


class SSOTests(unittest.TestCase):
    def test_default_disabled(self):
        with mock.patch.dict(os.environ, CLEAR):
            payload = sso.login_payload()
        self.assertFalse(payload["enabled"])
        self.assertIsNone(payload["loginUrl"])

    def test_enabled_builds_authorize_url(self):
        with mock.patch.dict(os.environ, ENABLED):
            payload = sso.login_payload()
        self.assertTrue(payload["enabled"])
        self.assertIn("client_id=haa-client", payload["loginUrl"])
        self.assertIn("response_type=code", payload["loginUrl"])

    def test_callback_without_config(self):
        with mock.patch.dict(os.environ, CLEAR):
            with self.assertRaises(ValueError):
                sso.callback(None, "abc", "state")

    def test_callback_reserved(self):
        with mock.patch.dict(os.environ, ENABLED):
            with self.assertRaises(ValueError) as ctx:
                sso.callback(None, "abc", "state")
        self.assertIn("预留", str(ctx.exception))

    def test_local_login_still_works(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            conn = db.init(path)
            user = auth.authenticate(conn, "chenke", "demo1234")
            self.assertEqual(user["role"], "accountant")
            conn.close()
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
