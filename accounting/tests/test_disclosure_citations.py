"""披露包的 CAS 37 条款引用测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402
from server.disclosure_template import STANDARDS, seed_disclosure_template  # noqa: E402


class DisclosureCitationTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_all_nine_citations_match_verified_cas37_articles(self):
        expected = {
            "D-01": "CAS 37 第五十七条第（一）项、第五十八条",
            "D-02": "CAS 37 第六十六条第（四）项",
            "D-03": "CAS 37 第六十六条第（四）项",
            "D-04": "CAS 37 第六十六条第（四）项",
            "D-05": "CAS 37 第六十六条第（一）项",
            "D-06": "CAS 37 第六十五条第（二）项",
            "D-07": "CAS 37 第六十七条第（一）项、第六十八条第（二）项",
            "D-08": "CAS 37 第六十八条第（四）项",
            "D-09": "CAS 37 第七十六、七十七条、第八十八条",
        }
        self.assertEqual(STANDARDS, expected)
        rows = self.conn.execute("SELECT code, standard FROM disclosure_item ORDER BY code").fetchall()
        self.assertEqual({r["code"]: r["standard"] for r in rows}, expected)
        data = {x["code"]: x["standard"] for x in service.bootstrap(self.conn)["disclosure"]}
        self.assertEqual(data, expected)

    def test_legacy_citation_is_refreshed_on_seed(self):
        self.conn.execute("UPDATE disclosure_item SET standard = 'CAS 37 第七十六条' WHERE code = 'D-01'")
        self.conn.commit()
        seed_disclosure_template(self.conn)
        standard = self.conn.execute("SELECT standard FROM disclosure_item WHERE code = 'D-01'").fetchone()[0]
        self.assertEqual(standard, STANDARDS["D-01"])


if __name__ == "__main__":
    unittest.main()
