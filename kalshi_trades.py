"""
kalshi_trades.py — Pull Kalshi trade data into a local DuckDB.

Modes:
  test         Smoke-test the public API.
  backfill     Pull every trade over the last N days (default 90).
  incremental  Pull new trades since the latest stored trade.
  stats        Print row counts and date ranges from the DB.

Examples:
  python kalshi_trades.py test
  python kalshi_trades.py backfill --days 90
  python kalshi_trades.py incremental
  python kalshi_trades.py stats

Notes:
  - Uses the public unauthenticated endpoint GET /trade-api/v2/markets/trades.
  - Trades are deduplicated by trade_id (ON CONFLICT DO NOTHING).
  - Time-window parallelism: the date range is split into per-day windows that
    are fetched concurrently, each paginating its own window. All fetchers push
    onto a single asyncio.Queue; one writer task batches inserts into DuckDB.
  - Tune MAX_CONCURRENCY / TARGET_RPS to your Kalshi tier. Basic tier ~10 req/s.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import aiohttp
import duckdb

# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

API_BASE     = "https://api.elections.kalshi.com/trade-api/v2"
TRADES_PATH  = "/markets/trades"
DEFAULT_DB   = "data/kalshi.duckdb"

PAGE_LIMIT       = 1000   # max per page
DAYS_DEFAULT     = 90
BUCKET_HOURS     = 2      # stay under the ~454K cursor cap per window
MAX_CONCURRENCY  = 8      # in-flight requests
TARGET_RPS       = 8.0    # token-bucket refill rate; basic tier ~10/s
WRITE_BATCH      = 5000   # rows to accumulate before flushing to DuckDB
MAX_RETRIES      = 6
REQ_TIMEOUT_S    = 30

log = logging.getLogger("kalshi")


# --------------------------------------------------------------------------- #
# Token-bucket rate limiter
# --------------------------------------------------------------------------- #

class TokenBucket:
    """Simple asyncio token-bucket rate limiter."""

    def __init__(self, rate: float, capacity: float):
        self.rate = rate
        self.capacity = capacity
        self.tokens = capacity
        self.updated = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, tokens: float = 1.0) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                self.tokens = min(
                    self.capacity,
                    self.tokens + (now - self.updated) * self.rate,
                )
                self.updated = now
                if self.tokens >= tokens:
                    self.tokens -= tokens
                    return
                wait = (tokens - self.tokens) / self.rate
            await asyncio.sleep(wait)


# --------------------------------------------------------------------------- #
# Kalshi API client
# --------------------------------------------------------------------------- #

@dataclass
class TradePage:
    trades: list[dict]
    cursor: str | None


class KalshiClient:
    def __init__(self, session: aiohttp.ClientSession, rate_limiter: TokenBucket):
        self.session = session
        self.rate_limiter = rate_limiter

    async def get_trades(
        self,
        *,
        min_ts: int | None = None,
        max_ts: int | None = None,
        ticker: str | None = None,
        cursor: str | None = None,
        limit: int = PAGE_LIMIT,
    ) -> TradePage:
        # Cursors don't preserve filters on Kalshi — must re-pass every page.
        params: dict[str, Any] = {"limit": limit}
        if min_ts is not None:
            params["min_ts"] = min_ts
        if max_ts is not None:
            params["max_ts"] = max_ts
        if ticker is not None:
            params["ticker"] = ticker
        if cursor:
            params["cursor"] = cursor

        url = f"{API_BASE}{TRADES_PATH}"

        for attempt in range(MAX_RETRIES):
            await self.rate_limiter.acquire()
            try:
                async with self.session.get(
                    url,
                    params=params,
                    timeout=aiohttp.ClientTimeout(total=REQ_TIMEOUT_S),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return TradePage(
                            trades=data.get("trades", []),
                            cursor=data.get("cursor") or None,
                        )
                    if resp.status == 429:
                        wait = (2 ** attempt) + random.random()
                        log.warning("429 rate-limited; backing off %.1fs", wait)
                        await asyncio.sleep(wait)
                        continue
                    if 500 <= resp.status < 600:
                        wait = (2 ** attempt) + random.random()
                        log.warning("HTTP %d; backing off %.1fs", resp.status, wait)
                        await asyncio.sleep(wait)
                        continue
                    body = await resp.text()
                    raise RuntimeError(f"HTTP {resp.status}: {body[:300]}")
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                wait = (2 ** attempt) + random.random()
                log.warning("Network error: %s; backing off %.1fs", e, wait)
                await asyncio.sleep(wait)

        raise RuntimeError(f"Gave up after {MAX_RETRIES} retries (params={params})")


# --------------------------------------------------------------------------- #
# DuckDB storage
# --------------------------------------------------------------------------- #

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS trades (
    trade_id           VARCHAR PRIMARY KEY,
    ticker             VARCHAR NOT NULL,
    count              DOUBLE,
    yes_price_cents    INTEGER,
    no_price_cents     INTEGER,
    taker_side         VARCHAR,
    taker_outcome_side VARCHAR,
    taker_book_side    VARCHAR,
    created_time       TIMESTAMP NOT NULL,
    created_ts         BIGINT NOT NULL,
    ingested_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_trades_ticker_ts ON trades(ticker, created_ts);
CREATE INDEX IF NOT EXISTS ix_trades_ts        ON trades(created_ts);
"""

INSERT_SQL = """
INSERT INTO trades (
    trade_id, ticker, count, yes_price_cents, no_price_cents,
    taker_side, taker_outcome_side, taker_book_side,
    created_time, created_ts
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT DO NOTHING
"""


class TradeStore:
    def __init__(self, path: str):
        self.con = duckdb.connect(path)
        self.con.execute(SCHEMA_SQL)

    def close(self) -> None:
        self.con.close()

    def latest_ts(self) -> int | None:
        row = self.con.execute("SELECT max(created_ts) FROM trades").fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def row_count(self) -> int:
        return int(self.con.execute("SELECT count(*) FROM trades").fetchone()[0])

    def insert_trades(self, trades: list[dict]) -> int:
        """Insert a batch of raw trade dicts. Returns number of rows attempted."""
        if not trades:
            return 0
        rows = [self._to_row(t) for t in trades]
        # DuckDB transactions are implicit; one executemany is one statement.
        self.con.executemany(INSERT_SQL, rows)
        return len(rows)

    @staticmethod
    def _to_row(t: dict) -> tuple:
        # created_time is RFC3339 like "2024-09-12T14:33:01Z"
        ct = t["created_time"]
        dt = datetime.fromisoformat(ct.replace("Z", "+00:00"))
        ts = int(dt.timestamp())
        # Prices come as decimal strings ("0.5600"); store as integer cents.
        yes = int(round(float(t.get("yes_price_dollars", "0")) * 100))
        no  = int(round(float(t.get("no_price_dollars",  "0")) * 100))
        cnt = float(t.get("count_fp", 0))
        return (
            t["trade_id"],
            t["ticker"],
            cnt,
            yes,
            no,
            t.get("taker_side"),
            t.get("taker_outcome_side"),
            t.get("taker_book_side"),
            dt,
            ts,
        )


# --------------------------------------------------------------------------- #
# Fetching: one window = one worker that paginates that time range
# --------------------------------------------------------------------------- #

async def fetch_window(
    client: KalshiClient,
    queue: asyncio.Queue,
    min_ts: int,
    max_ts: int,
    label: str,
) -> int:
    """Paginate one [min_ts, max_ts) window, push pages onto the queue."""
    cursor: str | None = None
    pulled = 0
    pages = 0
    while True:
        page = await client.get_trades(min_ts=min_ts, max_ts=max_ts, cursor=cursor)
        if page.trades:
            await queue.put(page.trades)
            pulled += len(page.trades)
            pages += 1
        if not page.cursor:
            break
        cursor = page.cursor
    log.info("[%s] %d trades over %d pages", label, pulled, pages)
    return pulled


async def writer_task(store: TradeStore, queue: asyncio.Queue, stats: dict) -> None:
    """Drain the queue, flush to DuckDB in WRITE_BATCH-sized chunks."""
    buffer: list[dict] = []
    while True:
        item = await queue.get()
        try:
            if item is None:
                if buffer:
                    store.insert_trades(buffer)
                    stats["written"] += len(buffer)
                    buffer.clear()
                return
            buffer.extend(item)
            if len(buffer) >= WRITE_BATCH:
                store.insert_trades(buffer)
                stats["written"] += len(buffer)
                log.info("Flushed %d (running total: %d)", len(buffer), stats["written"])
                buffer.clear()
        finally:
            queue.task_done()


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

async def run_backfill(db_path: str, days: int) -> None:
    end_ts = int(time.time())
    start_ts = end_ts - days * 86400
    log.info(
        "Backfill window: %s → %s (%d days)",
        datetime.fromtimestamp(start_ts, tz=timezone.utc),
        datetime.fromtimestamp(end_ts,   tz=timezone.utc),
        days,
    )

    store = TradeStore(db_path)
    queue: asyncio.Queue = asyncio.Queue(maxsize=64)
    stats = {"written": 0}
    rate_limiter = TokenBucket(rate=TARGET_RPS, capacity=TARGET_RPS * 2)
    sem = asyncio.Semaphore(MAX_CONCURRENCY)

    bucket_secs = BUCKET_HOURS * 3600
    windows: list[tuple[int, int]] = []
    cur = start_ts
    while cur < end_ts:
        nxt = min(cur + bucket_secs, end_ts)
        windows.append((cur, nxt))
        cur = nxt
    log.info("Split into %d windows of %dh; concurrency=%d",
             len(windows), BUCKET_HOURS, MAX_CONCURRENCY)

    async with aiohttp.ClientSession(headers={"Accept": "application/json"}) as session:
        client = KalshiClient(session, rate_limiter)
        writer = asyncio.create_task(writer_task(store, queue, stats))

        async def worker(idx: int, lo: int, hi: int) -> int:
            day = datetime.fromtimestamp(lo, tz=timezone.utc).date().isoformat()
            label = f"{idx+1:>3}/{len(windows)} {day}"
            async with sem:
                try:
                    return await fetch_window(client, queue, lo, hi, label)
                except Exception as e:
                    log.exception("[%s] failed: %s", label, e)
                    return 0

        tasks = [asyncio.create_task(worker(i, lo, hi))
                 for i, (lo, hi) in enumerate(windows)]
        try:
            results = await asyncio.gather(*tasks)
            log.info("Workers done. Total fetched: %d", sum(results))
        finally:
            await queue.put(None)
            await writer

    log.info("Backfill complete. Rows in DB: %d", store.row_count())
    store.close()


async def run_incremental(db_path: str, fallback_days: int) -> None:
    store = TradeStore(db_path)
    latest = store.latest_ts()
    end_ts = int(time.time())
    if latest is None:
        latest = end_ts - fallback_days * 86400
        log.info("DB empty; using fallback lookback %d days", fallback_days)
    else:
        # Subtract 1s in case multiple trades share the boundary timestamp;
        # ON CONFLICT will dedupe the overlap.
        latest -= 1

    log.info(
        "Incremental window: %s → %s",
        datetime.fromtimestamp(latest, tz=timezone.utc),
        datetime.fromtimestamp(end_ts, tz=timezone.utc),
    )

    queue: asyncio.Queue = asyncio.Queue(maxsize=64)
    stats = {"written": 0}
    rate_limiter = TokenBucket(rate=TARGET_RPS, capacity=TARGET_RPS * 2)

    async with aiohttp.ClientSession(headers={"Accept": "application/json"}) as session:
        client = KalshiClient(session, rate_limiter)
        writer = asyncio.create_task(writer_task(store, queue, stats))
        try:
            await fetch_window(client, queue, latest, end_ts, "incremental")
        finally:
            await queue.put(None)
            await writer

    log.info("Incremental complete. Rows in DB: %d", store.row_count())
    store.close()


def cmd_stats(db_path: str) -> None:
    store = TradeStore(db_path)
    total = store.row_count()
    print(f"Total trades:    {total:,}")
    if total == 0:
        store.close()
        return
    row = store.con.execute("""
        SELECT min(created_time), max(created_time), count(DISTINCT ticker)
        FROM trades
    """).fetchone()
    print(f"Date range:      {row[0]}  →  {row[1]}")
    print(f"Unique tickers:  {row[2]:,}")

    print("\nTop 10 tickers by trade count:")
    for ticker, n in store.con.execute("""
        SELECT ticker, count(*) AS n
        FROM trades GROUP BY ticker ORDER BY n DESC LIMIT 10
    """).fetchall():
        print(f"  {ticker:40s}  {n:>10,}")

    print("\nTrades per day (last 14):")
    for day, n in store.con.execute("""
        SELECT date_trunc('day', created_time) AS d, count(*) AS n
        FROM trades
        WHERE created_time > current_timestamp - INTERVAL 14 DAY
        GROUP BY d ORDER BY d DESC
    """).fetchall():
        print(f"  {day.date()}  {n:>10,}")
    store.close()


def cmd_freshness(db_path: str, max_age_hours: float) -> None:
    """Print data freshness stats; exit 1 if latest trade is older than max_age_hours."""
    import sys
    store = TradeStore(db_path)
    total = store.row_count()
    if total == 0:
        print("STALE: trades table is empty")
        store.close()
        sys.exit(1)

    row = store.con.execute("""
        SELECT
            max(created_time)                                          AS latest,
            extract('epoch' FROM (now() - max(created_time))) / 3600  AS hours_ago,
            count(*) FILTER (WHERE created_time > now() - INTERVAL 24 HOUR) AS last_24h
        FROM trades
    """).fetchone()
    latest, hours_ago, last_24h = row

    status = "OK" if hours_ago <= max_age_hours else "STALE"
    print(f"Status:          {status}")
    print(f"Latest trade:    {latest} UTC")
    print(f"Hours since:     {hours_ago:.1f}h  (threshold: {max_age_hours}h)")
    print(f"Total rows:      {total:,}")
    print(f"Trades (last 24h): {last_24h:,}")
    store.close()

    if hours_ago > max_age_hours:
        sys.exit(1)


async def cmd_test() -> None:
    rate_limiter = TokenBucket(rate=TARGET_RPS, capacity=TARGET_RPS * 2)
    async with aiohttp.ClientSession() as session:
        client = KalshiClient(session, rate_limiter)
        page = await client.get_trades(limit=5)
        print(f"OK: got {len(page.trades)} trade(s); "
              f"cursor={'yes' if page.cursor else 'no'}")
        for t in page.trades[:5]:
            print(f"  {t['ticker']:40s}  {t['created_time']}  "
                  f"yes={t.get('yes_price_dollars'):>6}  "
                  f"count={t.get('count_fp')}")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    p = argparse.ArgumentParser(description="Kalshi trade scraper → DuckDB")
    p.add_argument("--db", default=DEFAULT_DB, help=f"DuckDB file (default: {DEFAULT_DB})")
    sub = p.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("backfill", help="Pull every trade over the last N days")
    pb.add_argument("--days", type=int, default=DAYS_DEFAULT,
                    help=f"Lookback in days (default: {DAYS_DEFAULT})")

    pi = sub.add_parser("incremental", help="Pull trades since latest stored")
    pi.add_argument("--fallback-days", type=int, default=1,
                    help="Lookback days if DB is empty (default: 1)")

    sub.add_parser("stats", help="Print DB stats")
    sub.add_parser("test",  help="Smoke-test the API")

    pf = sub.add_parser("freshness", help="Print data freshness; exit 1 if stale")
    pf.add_argument("--max-age-hours", type=float, default=2.0,
                    help="Hours before data is considered stale (default: 2)")

    args = p.parse_args()
    if args.cmd == "backfill":
        asyncio.run(run_backfill(args.db, args.days))
    elif args.cmd == "incremental":
        asyncio.run(run_incremental(args.db, args.fallback_days))
    elif args.cmd == "stats":
        cmd_stats(args.db)
    elif args.cmd == "test":
        asyncio.run(cmd_test())
    elif args.cmd == "freshness":
        cmd_freshness(args.db, args.max_age_hours)


if __name__ == "__main__":
    main()
