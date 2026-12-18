"""行情源测试：解析、兜底、落库。全部用固定报文，不依赖网络。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402
from server import market_feed  # noqa: E402

CFETS = {
    "head": {"rep_code": "200"},
    "records": [
        {"date": "2026-11-02", "values": ["6.7146"]},
        {"date": "2026-10-30", "values": ["6.7138"]},
    ],
}
ERAPI = {
    "result": "success",
    "time_last_update_unix": 1793587200,
    "rates": {"CNY": 6.66, "EUR": 0.896073},
}


def cfets_http(url):
    if "USD/CNY" in url:
        return {"records": [{"date": "2026-11-02", "values": ["6.7146"]}]}
    return {"records": [{"date": "2026-11-02", "values": ["7.4650"]}]}


class FeedTests(unittest.TestCase):
    def test_cfets_parse(self):
        quote = market_feed.fetch_cfets(["USD/CNY", "EUR/CNY"], http=cfets_http)
        self.assertEqual(quote.as_of, date(2026, 11, 2))
        self.assertEqual(quote.spot["USD/CNY"], Decimal("6.7146"))
        self.assertEqual(quote.spot["EUR/CNY"], Decimal("7.4650"))
        self.assertIn("CFETS", quote.source)

    def test_erapi_parse(self):
        quote = market_feed.fetch_erapi(["USD/CNY", "EUR/CNY"], http=lambda url: ERAPI)
        self.assertEqual(quote.spot["USD/CNY"], Decimal("6.66"))
        self.assertAlmostEqual(float(quote.spot["EUR/CNY"]), 6.66 / 0.896073, places=6)

    def test_fallback_to_erapi(self):
        config = market_feed.load_config()
        config["provider_order"] = ["cfets", "erapi"]

        def http(url):
            if "chinamoney" in url:
                raise OSError("blocked")
            return ERAPI

        quote = market_feed.fetch_fx(config, http=http)
        self.assertIn("er-api", quote.source)
        self.assertTrue(quote.warnings)

    def test_build_forwards(self):
        config = market_feed.load_config()
        quote = market_feed.FxQuote(as_of=date(2026, 11, 2), spot={"USD/CNY": Decimal("6.7146")}, source="test")
        data = market_feed.build_market(quote, config)
        self.assertEqual(Decimal(data["fx_forward"]["USD/CNY"]), Decimal("6.7336"))
        self.assertEqual(data["source"], "test")
        self.assertIn("CNY-3Y", data["rates"])

    def test_update_writes_provenance(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        conn = db.init(path)
        try:
            config = market_feed.load_config()
            quote = market_feed.FxQuote(
                as_of=date(2026, 11, 2),
                spot={"USD/CNY": Decimal("6.7146"), "EUR/CNY": Decimal("7.4650")},
                source="CFETS 人民币汇率中间价",
            )
            data = market_feed.update(conn, actor="陈可", config=config, fetcher=lambda *a, **k: quote)
            self.assertEqual(data["as_of"], "2026-11-02")

            row = conn.execute("SELECT * FROM market_data WHERE kind='fx_spot' AND key='USD/CNY'").fetchone()
            self.assertEqual(float(row["value"]), 6.7146)
            self.assertIn("CFETS", row["source"])
            self.assertTrue(row["fetched_at"])

            meta = service.market_meta(conn)
            self.assertEqual(meta["as_of"], "2026-11-02")
        finally:
            conn.close()
            os.unlink(path)

    def test_refresh_market_service(self):
        import os
        from unittest import mock

        environ = mock.patch.dict(os.environ, {"HAA_MODE": "connected"})
        environ.start()
        self.addCleanup(environ.stop)
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        conn = db.init(path)
        try:
            user = auth.authenticate(conn, "chenke", "demo1234")
            quote = market_feed.FxQuote(
                as_of=date(2026, 11, 2),
                spot={"USD/CNY": Decimal("6.70"), "EUR/CNY": Decimal("7.46")},
                source="测试源",
            )
            with patch("server.market_feed.fetch_fx", return_value=quote):
                result = service.refresh_market(conn, user)
            self.assertEqual(result["market"]["source"], "测试源")
            self.assertEqual(result["market"]["as_of"], "2026-11-02")

            mkt = service.market(conn)
            self.assertEqual(mkt.fx_spot["USD/CNY"], Decimal("6.70"))
        finally:
            conn.close()
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
