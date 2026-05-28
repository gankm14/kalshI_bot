"""
pull_markets.py — Fetch Kalshi market metadata and upsert into DuckDB.

Upserts page-by-page (no full accumulation in memory) so it runs safely
even when there are hundreds of thousands of open markets.

Fetches:
  - open    markets: all pages (up to --open-pages cap)
  - closed  markets: all pages (up to --closed-pages cap)
  - settled markets: up to --settled-pages pages (most recent settlements)

Usage:
  python scripts/pull_markets.py [--db data/kalshi.duckdb]
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import random
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import aiohttp
import duckdb

sys.path.insert(0, str(Path(__file__).parent.parent))
from kalshi_trades import TokenBucket

# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

API_BASE    = "https://api.elections.kalshi.com/trade-api/v2"
DEFAULT_DB  = "data/kalshi.duckdb"

PAGE_LIMIT          = 1000
TARGET_RPS          = 8.0
MAX_RETRIES         = 6
REQ_TIMEOUT_S       = 30
DEFAULT_OPEN_PAGES    = 50    # ~50K open markets; Kalshi has 150K+ but daily delta is small
DEFAULT_CLOSED_PAGES  = 50
DEFAULT_SETTLED_PAGES = 50    # most recent ~50K settled markets

log = logging.getLogger("kalshi.markets")

# --------------------------------------------------------------------------- #
# Schema
# --------------------------------------------------------------------------- #

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS markets (
    ticker          VARCHAR PRIMARY KEY,
    event_ticker    VARCHAR,
    series_ticker   VARCHAR,
    title           VARCHAR,
    status          VARCHAR,
    open_time       TIMESTAMP,
    close_time      TIMESTAMP,
    expiration_time TIMESTAMP,
    settled_time    TIMESTAMP,
    result          VARCHAR,
    yes_price       DOUBLE,
    volume          DOUBLE,
    open_interest   DOUBLE,
    fetched_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_markets_event  ON markets(event_ticker);
CREATE INDEX IF NOT EXISTS ix_markets_status ON markets(status);
CREATE INDEX IF NOT EXISTS ix_markets_close  ON markets(close_time);
"""

UPSERT_SQL = """
INSERT INTO markets (
    ticker, event_ticker, series_ticker, title, status,
    open_time, close_time, expiration_time, settled_time,
    result, yes_price, volume, open_interest
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (ticker) DO UPDATE SET
    status          = excluded.status,
    close_time      = excluded.close_time,
    expiration_time = excluded.expiration_time,
    settled_time    = CASE WHEN excluded.result IS NOT NULL
                           THEN excluded.settled_time
                           ELSE markets.settled_time END,
    result          = CASE WHEN excluded.result IS NOT NULL
                           THEN excluded.result
                           ELSE markets.result END,
    yes_price       = excluded.yes_price,
    volume          = excluded.volume,
    open_interest   = excluded.open_interest,
    fetched_at      = now()
"""

# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _parse_ts(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(val.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def _series(event_ticker: str) -> str:
    return event_ticker.split("-")[0] if event_ticker else ""


def _to_row(m: dict) -> tuple:
    result_raw = m.get("result") or ""
    result = result_raw if result_raw else None
    settled_time = _parse_ts(m.get("updated_time")) if result else None
    try:
        yes_price = float(m["last_price_dollars"]) if m.get("last_price_dollars") else None
    except (ValueError, TypeError):
        yes_price = None
    return (
        m.get("ticker", ""),
        m.get("event_ticker", ""),
        _series(m.get("event_ticker", "")),
        m.get("title", ""),
        m.get("status", ""),
        _parse_ts(m.get("open_time")),
        _parse_ts(m.get("close_time")),
        _parse_ts(m.get("expiration_time")),
        settled_time,
        result,
        yes_price,
        float(m.get("volume_fp") or 0),
        float(m.get("open_interest_fp") or 0),
    )

# --------------------------------------------------------------------------- #
# API client
# --------------------------------------------------------------------------- #

class MarketsClient:
    def __init__(self, session: aiohttp.ClientSession, limiter: TokenBucket):
        self.session = session
        self.limiter = limiter

    async def get_page(
        self, status: str, cursor: str | None = None
    ) -> tuple[list[dict], str | None]:
        params: dict[str, Any] = {"limit": PAGE_LIMIT, "status": status}
        if cursor:
            params["cursor"] = cursor
        url = f"{API_BASE}/markets"

        for attempt in range(MAX_RETRIES):
            await self.limiter.acquire()
            try:
                async with self.session.get(
                    url, params=params,
                    timeout=aiohttp.ClientTimeout(total=REQ_TIMEOUT_S),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return data.get("markets", []), data.get("cursor") or None
                    if resp.status in (429, 503):
                        wait = (2 ** attempt) + random.random()
                        log.warning("HTTP %d; backing off %.1fs", resp.status, wait)
                        await asyncio.sleep(wait)
                        continue
                    if 500 <= resp.status < 600:
                        wait = (2 ** attempt) + random.random()
                        log.warning("HTTP %d; backing off %.1fs", resp.status, wait)
                        await asyncio.sleep(wait)
                        continue
                    body = await resp.text()
                    raise RuntimeError(f"HTTP {resp.status}: {body[:200]}")
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                wait = (2 ** attempt) + random.random()
                log.warning("Network error: %s; retrying in %.1fs", e, wait)
                await asyncio.sleep(wait)
        raise RuntimeError(f"Gave up after {MAX_RETRIES} retries (status={status})")

# --------------------------------------------------------------------------- #
# Fetch + stream-upsert
# --------------------------------------------------------------------------- #

async def pull_status(
    client: MarketsClient,
    con: duckdb.DuckDBPyConnection,
    status: str,
    max_pages: int,
) -> int:
    cursor = None
    total = 0
    page_num = 0
    while True:
        markets, cursor = await client.get_page(status, cursor)
        if markets:
            rows = [_to_row(m) for m in markets]
            con.executemany(UPSERT_SQL, rows)
            total += len(rows)
        page_num += 1
        log.info("[%s] page %d: %d markets (upserted total: %d)",
                 status, page_num, len(markets), total)
        if not cursor:
            break
        if page_num >= max_pages:
            log.info("[%s] reached page cap %d, stopping", status, max_pages)
            break
    return total

# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

async def run(db_path: str, open_pages: int, closed_pages: int, settled_pages: int) -> None:
    con = duckdb.connect(db_path)
    con.execute(SCHEMA_SQL)

    limiter = TokenBucket(rate=TARGET_RPS, capacity=TARGET_RPS * 2)
    grand_total = 0

    async with aiohttp.ClientSession(headers={"Accept": "application/json"}) as session:
        client = MarketsClient(session, limiter)
        for status, cap in [("open", open_pages), ("closed", closed_pages), ("settled", settled_pages)]:
            log.info("Fetching %s markets (cap: %d pages)...", status, cap)
            n = await pull_status(client, con, status, cap)
            log.info("Done %s: %d markets upserted", status, n)
            grand_total += n

    row = con.execute(
        "SELECT count(*), count(*) FILTER (WHERE result IS NOT NULL) FROM markets"
    ).fetchone()
    log.info("markets table: %d total rows, %d with results | run upserted: %d",
             row[0], row[1], grand_total)
    con.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(description="Pull Kalshi market metadata → DuckDB")
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--open-pages",    type=int, default=DEFAULT_OPEN_PAGES)
    p.add_argument("--closed-pages",  type=int, default=DEFAULT_CLOSED_PAGES)
    p.add_argument("--settled-pages", type=int, default=DEFAULT_SETTLED_PAGES)
    args = p.parse_args()
    asyncio.run(run(args.db, args.open_pages, args.closed_pages, args.settled_pages))


if __name__ == "__main__":
    main()
