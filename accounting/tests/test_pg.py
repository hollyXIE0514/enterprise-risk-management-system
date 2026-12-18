"""PostgreSQL 兼容层测试；有 HAA_TEST_PG_DSN 时跑真实库。"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db  # noqa: E402
from server.pg import translate  # noqa: E402

PG_DSN = os.environ.get("HAA_TEST_PG_DSN", "")


class TranslateTests(unittest.TestCase):
    def test_placeholders(self):
        self.assertEqual(
            translate("SELECT * FROM t WHERE id = ? AND name = ?"),
            "SELECT * FROM t WHERE id = %s AND name = %s",
        )

    def test_question_mark_in_string_kept(self):
        self.assertIn("'a?b'", translate("SELECT 'a?b', ?"))

    def test_datetime_now(self):
        self.assertIn("to_char(now()", translate("UPDATE t SET x = datetime('now')"))

    def test_insert_or_replace(self):
        sql = translate("INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)")
        self.assertIn("ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", sql)
        self.assertIn("VALUES (%s, %s)", sql)

    def test_insert_or_ignore(self):
        sql = translate("INSERT OR IGNORE INTO entity (id, name) VALUES (?, ?)")
        self.assertIn("ON CONFLICT DO NOTHING", sql)

    def test_target_detection(self):
        self.assertTrue(db.is_postgres_target("postgresql://u:p@h/db"))
        self.assertTrue(db.is_postgres_target("postgres://u:p@h/db"))
        self.assertFalse(db.is_postgres_target("server/haa.db"))


@unittest.skipUnless(PG_DSN, "需要 HAA_TEST_PG_DSN 指向可重建的 PostgreSQL")
class RealPostgresTests(unittest.TestCase):
    def test_init_and_counts(self):
        db.reset(PG_DSN)
        conn = db.init(PG_DSN)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 5)
            self.assertEqual(conn.execute("SELECT mode FROM (SELECT 'ok' AS mode) t").fetchone()[0], "ok")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
