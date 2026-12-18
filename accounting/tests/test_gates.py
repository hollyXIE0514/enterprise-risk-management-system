"""资格闸门、终止判断与诊断建议测试。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class GateTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _pending(self) -> str:
        created = service.create_relation(self.conn, {
            "exposureId": "EXP-2026-005", "type": "远期", "notional": 2400000,
        }, actor="陈可")
        return created["id"]

    def _patch_payload(self, relation_id: str, **changes) -> None:
        row = self.conn.execute("SELECT payload_json FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
        payload = json.loads(row["payload_json"])
        for key, value in changes.items():
            if key == "rating":
                payload["instrument"]["credit_rating"] = value
            else:
                payload[key] = value
        self.conn.execute("UPDATE hedge_relation SET payload_json = ? WHERE id = ?",
                          (json.dumps(payload, ensure_ascii=False), relation_id))
        self.conn.commit()

    def test_approve_blocks_weak_rating(self):
        relation_id = self._pending()
        self._patch_payload(relation_id, rating="BB")
        with self.assertRaises(ValueError):
            service.approve(self.conn, relation_id, self.reviewer, "approved")

    def test_approve_blocks_low_correlation(self):
        relation_id = self._pending()
        self._patch_payload(relation_id, correlation=0.5)
        with self.assertRaises(ValueError):
            service.approve(self.conn, relation_id, self.reviewer, "approved")

    def test_approve_allows_warnings(self):
        relation_id = self._pending()
        result = service.approve(self.conn, relation_id, self.reviewer, "approved")
        self.assertEqual(result["status"], "active")

    def test_run_test_blocks_zero_valuation(self):
        relation_id = self._pending()
        service.approve(self.conn, relation_id, self.reviewer, "approved")
        with self.assertRaises(ValueError):
            service.run_test(self.conn, relation_id)

    def test_generate_requires_test(self):
        relation_id = self._pending()
        service.approve(self.conn, relation_id, self.reviewer, "approved")
        self.conn.execute(
            "UPDATE valuation SET instrument_fv = 10000, hedged_pv = -9000 WHERE relation_id = ?",
            (relation_id,),
        )
        self.conn.commit()
        with self.assertRaises(ValueError):
            service.generate_entries(self.conn, relation_id, self.accountant)

        service.run_test(self.conn, relation_id)
        result = service.generate_entries(self.conn, relation_id, self.accountant)
        self.assertTrue(result["entries"])

    def test_terminate_reserve_judgment(self):
        with self.assertRaises(ValueError):
            service.terminate(self.conn, "H-2026-031", "release", self.reviewer,
                              forecast_probable=True)
        with self.assertRaises(ValueError):
            service.terminate(self.conn, "H-2026-031", "retain", self.reviewer,
                              forecast_probable=False)

    def test_diagnosis_recommendation(self):
        causes = service.diagnose_relation(self.conn, "H-2026-007")["causes"]
        by_code = {c["code"]: c["recommendation"] for c in causes}
        self.assertEqual(by_code["ratio"], "rebalance")
        self.assertEqual(by_code["expired"], "terminate")


if __name__ == "__main__":
    unittest.main()
