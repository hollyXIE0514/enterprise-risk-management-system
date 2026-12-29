"""预警清单与关系实时状态一致性测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402


class AlertConsistencyTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_warning_relation_has_live_alert_even_when_alert_table_is_empty(self):
        self.conn.execute("DELETE FROM alert")
        self.conn.commit()
        data = service.bootstrap(self.conn)
        warning = next(r for r in data["relations"] if r["status"] == "warning")
        alerts = [a for a in data["alerts"] if a["relationId"] == warning["id"]]
        self.assertTrue(alerts)
        self.assertTrue(any(a["level"] == "red" and "比率" in a["title"] for a in alerts))

    def test_live_alerts_ignore_stale_seed_rows(self):
        self.conn.execute("DELETE FROM alert")
        self.conn.commit()
        data = service.bootstrap(self.conn)
        # Terminal relations do not contribute stale warnings.
        terminated = {r["id"] for r in data["relations"] if r["status"] == "terminated"}
        self.assertFalse(any(a["relationId"] in terminated for a in data["alerts"]))
        self.assertTrue(all(a["meta"].startswith("实时诊断") for a in data["alerts"]))


if __name__ == "__main__":
    unittest.main()
