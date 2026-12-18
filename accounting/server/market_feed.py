"""行情源：从公开接口拉取外汇即期价，叠加配置的掉期点生成远期价。

数据源优先级：
1. CFETS（中国外汇交易中心）人民币汇率中间价，境内官方口径
2. open.er-api.com（ECB/市场聚合），作为兜底

商品价格与利率曲线暂时来自配置文件，因为免费且稳定的境内源不好找；
接口预留了 provider 顺序，后续可以替换。
"""

from __future__ import annotations

import json
import sqlite3
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path



CONFIG_PATH = Path(__file__).resolve().parent / "market_config.json"
CFETS_URL = "https://www.chinamoney.com.cn/ags/ms/cm-u-bk-ccpr/CcprHisNew"
ERAPI_URL = "https://open.er-api.com/v6/latest/USD"
UA = "Mozilla/5.0 (compatible; HAA/0.3)"


class FeedError(RuntimeError):
    pass


@dataclass
class FxQuote:
    as_of: date
    spot: dict[str, Decimal]
    source: str
    warnings: list[str] = field(default_factory=list)


def load_config(path: Path | str | None = None) -> dict:
    return json.loads(Path(path or CONFIG_PATH).read_text(encoding="utf-8"))


def _get_json(url: str, timeout: int = 8, http=None) -> dict:
    if http is not None:
        return http(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_cfets(pairs: list[str], timeout: int = 8, http=None, today: date | None = None) -> FxQuote:
    today = today or date.today()
    start = today - timedelta(days=10)
    spot: dict[str, Decimal] = {}
    dates: list[date] = []

    for pair in pairs:
        url = f"{CFETS_URL}?startDate={start.isoformat()}&endDate={today.isoformat()}&currency={pair}"
        payload = _get_json(url, timeout=timeout, http=http)
        records = payload.get("records") or []
        if not records:
            raise FeedError(f"CFETS 没有返回 {pair} 的中间价")
        latest = max(records, key=lambda r: r["date"])
        value = latest["values"][0]
        spot[pair] = Decimal(str(value))
        dates.append(date.fromisoformat(latest["date"]))

    return FxQuote(as_of=max(dates), spot=spot, source="CFETS 人民币汇率中间价")


def fetch_erapi(pairs: list[str], timeout: int = 8, http=None, today: date | None = None) -> FxQuote:
    payload = _get_json(ERAPI_URL, timeout=timeout, http=http)
    if payload.get("result") != "success":
        raise FeedError("er-api 返回失败")
    rates = payload.get("rates") or {}
    usd_cny = rates.get("CNY")
    eur_usd = rates.get("EUR")
    if not usd_cny or not eur_usd:
        raise FeedError("er-api 缺少 CNY 或 EUR")

    spot = {
        "USD/CNY": Decimal(str(usd_cny)),
        "EUR/CNY": Decimal(str(usd_cny)) / Decimal(str(eur_usd)),
    }
    missing = [p for p in pairs if p not in spot]
    if missing:
        raise FeedError(f"er-api 不支持 {', '.join(missing)}")
    as_of = date.fromtimestamp(payload.get("time_last_update_unix", 0)) if payload.get("time_last_update_unix") else (today or date.today())
    return FxQuote(as_of=as_of, spot={p: spot[p] for p in pairs}, source="open.er-api.com")


def fetch_fx(config: dict, http=None, today: date | None = None) -> FxQuote:
    pairs = list(config.get("pairs", ["USD/CNY", "EUR/CNY"]))
    timeout = int(config.get("timeout", 8))
    errors: list[str] = []

    providers = {"cfets": fetch_cfets, "erapi": fetch_erapi}
    for name in config.get("provider_order", ["cfets", "erapi"]):
        provider = providers.get(name)
        if provider is None:
            continue
        try:
            quote = provider(pairs, timeout=timeout, http=http, today=today)
            if errors:
                quote.warnings.extend(errors)
            return quote
        except Exception as exc:  # 网络、解析、缺数据都走下一个源
            errors.append(f"{name} 失败：{exc}")

    raise FeedError("；".join(errors) or "没有可用的行情源")


def build_market(quote: FxQuote, config: dict) -> dict:
    points = {k: Decimal(str(v)) for k, v in config.get("swap_points", {}).items()}
    forwards = {}
    for pair, spot in quote.spot.items():
        forwards[pair] = (spot + points.get(pair, Decimal("0"))).quantize(Decimal("0.000001"))
    return {
        "as_of": quote.as_of.isoformat(),
        "fx_spot": {k: str(v) for k, v in quote.spot.items()},
        "fx_forward": {k: str(v) for k, v in forwards.items()},
        "commodity": {k: str(v) for k, v in config.get("commodity", {}).items()},
        "rates": {k: str(v) for k, v in config.get("rates", {}).items()},
        "source": quote.source,
        "warnings": quote.warnings,
    }


def update(conn: sqlite3.Connection, actor: str = "系统", config: dict | None = None,
           fetcher=None, http=None, today: date | None = None) -> dict:
    config = config or load_config()
    quote = fetcher(config, http=http, today=today) if fetcher else fetch_fx(config, http=http, today=today)
    data = build_market(quote, config)
    fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    for kind in ("fx_spot", "fx_forward", "commodity", "rates"):
        for key, value in data[kind].items():
            conn.execute(
                """INSERT INTO market_data (kind, key, value, as_of, source, fetched_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(kind, key) DO UPDATE SET
                     value = excluded.value, as_of = excluded.as_of,
                     source = excluded.source, fetched_at = excluded.fetched_at""",
                (kind, key, str(value), data["as_of"], data["source"], fetched_at),
            )

    from . import audit

    audit.append(conn, actor, "刷新行情", "market", "MARKET",
                 f"{data['source']}，{data['as_of']}", fetched_at)
    conn.commit()
    return data


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="刷新市场数据")
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "haa.db"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    from . import db

    config = load_config()
    if args.dry_run:
        quote = fetch_fx(config)
        print(json.dumps(build_market(quote, config), ensure_ascii=False, indent=2))
        return 0

    conn = db.init(args.db)
    data = update(conn)
    conn.close()
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
