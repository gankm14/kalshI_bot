# Kalshi Bot

A data pipeline and analysis framework for Kalshi prediction market trade data.

## Project goals

1. Maintain a complete local history of all public Kalshi trades in DuckDB.
2. Run ad-hoc analysis on market structure, volume patterns, and price behaviour.
3. Eventually build a trading bot (`bot/`) that acts on signals derived from the data.

## Folder structure

```
kalshi_bot/
├── data/               # Local DB and raw data files (gitignored)
│   └── kalshi.duckdb
├── scripts/            # One-off data pulls and utilities
├── analysis/           # Notebooks and SQL queries
├── notes/              # Markdown write-ups of findings
│   └── findings.md
├── bot/                # Production bot code (future)
├── kalshi_trades.py    # Core pipeline: backfill, incremental, stats
├── q.py                # Ad-hoc DuckDB query helper
├── test_window.py      # Verify a 2h API window fits under the cursor cap
├── config.example.py   # Credential template — copy to config.py and fill in
└── requirements.txt
```

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp config.example.py config.py   # fill in your API key
```

## Running the pipeline

### Smoke-test the API
```bash
python kalshi_trades.py test
```

### Backfill historical data
```bash
python kalshi_trades.py backfill --days 90
```

Splits the window into 2h buckets (12 per day) fetched concurrently at 8 req/s.
The public endpoint serves roughly the last 67 days; older data requires auth.

### Incremental top-up (run on a schedule)
```bash
python kalshi_trades.py incremental
```

Pulls all trades since the latest stored timestamp. Safe to re-run — duplicates
are dropped by primary key.

### Print DB stats
```bash
python kalshi_trades.py stats
```

### Ad-hoc queries
```bash
python q.py "SELECT count(*) FROM trades"
python q.py "SELECT ticker, count(*) n FROM trades GROUP BY 1 ORDER BY 2 DESC LIMIT 10"
```

## Key tuning constants (`kalshi_trades.py`)

| Constant | Default | Notes |
|---|---|---|
| `BUCKET_HOURS` | 2 | Window size per worker. 24h hit the ~454K cursor cap; 2h stays well under. |
| `MAX_CONCURRENCY` | 8 | In-flight requests. Safe for basic Kalshi tier. |
| `TARGET_RPS` | 8.0 | Token-bucket rate. Basic tier allows ~10/s. |
| `WRITE_BATCH` | 5000 | Rows buffered before flushing to DuckDB. |

## Schema

```sql
trades (
  trade_id            VARCHAR PRIMARY KEY,
  ticker              VARCHAR NOT NULL,
  count               DOUBLE,          -- contracts traded
  yes_price_cents     INTEGER,         -- 0-100
  no_price_cents      INTEGER,         -- 0-100
  taker_side          VARCHAR,         -- 'yes' | 'no'
  taker_outcome_side  VARCHAR,
  taker_book_side     VARCHAR,         -- 'bid' | 'ask'
  created_time        TIMESTAMP,       -- UTC
  created_ts          BIGINT,          -- unix seconds, indexed
  ingested_at         TIMESTAMP
)
```

## Known data notes

- **Public API history wall**: the unauthenticated endpoint serves roughly the last 67 days. A 90-day backfill request yields ~67 days of real data.
- **Cursor cap**: each paginated window caps at ~454K–525K trades. `BUCKET_HOURS=2` keeps windows safely under this.
- **Kalshi platform outages**: several complete 1-hour blackouts appear throughout the dataset (Apr/May 2026). These are real events, not collector gaps.
- **March 18–21 boundary data**: the first few days of the API's history window are unreliable at hourly granularity. Use April 1 onward for time-series analysis.
- **March 30–31 partial data**: cursor timeouts during the 90-day backfill left ~7 windows incomplete. Exclude these dates from hourly analysis.
