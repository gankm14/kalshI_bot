"""
OvernightFadeStrategy — fade large overnight price moves during US hours.

For each (ticker, calendar date), measure the yes_price change between:
  - overnight start: last trade with created_time hour ∈ [22,23] of prior day
                     OR first trade with hour ∈ [0,5] of current day
  - overnight end:   last trade with hour ∈ [0,5] of current day

If |delta| > 10¢, signal a fade entry at the FIRST trade with hour ∈ [13,17] of
the same UTC day. Direction: opposite of the overnight move.

Exit (first to fire):
  - half-reversion of the overnight move
  - 21:00 UTC end-of-window (last trade in [13,21] window)
  - inferred settlement

⚠️  The 00-06 UTC window definition assumes UTC-stable markets. Overnight
volume on Kalshi is thin, so signals will be sparse outside of crypto / 24h
markets. Sports markets typically don't trade overnight UTC unless they're
international; expect category skew toward crypto and FX.

⚠️  Forward-looking bias: the overnight window is closed before we enter, so
no lookahead bias in the trigger. The settlement filter (1h inactivity proxy)
still applies to exit pricing.
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from analysis.backtest.signals import Exit, Position, Signal
from analysis.backtest.strategy import Strategy

log = logging.getLogger("backtest.overnight_fade")

_PRECOMPUTE_SQL = """
WITH
universe AS (
    SELECT DISTINCT ticker FROM trades
    WHERE created_time >= ?::TIMESTAMP
      AND created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
),
last_ts AS (
    SELECT t.ticker, max(t.created_time) AS last_time
    FROM trades t INNER JOIN universe u ON t.ticker = u.ticker
    GROUP BY t.ticker
),
final_price AS (
    SELECT l.ticker, l.last_time, t.yes_price_cents AS final_yes
    FROM last_ts l
    INNER JOIN trades t ON t.ticker = l.ticker AND t.created_time = l.last_time
    QUALIFY row_number() OVER (PARTITION BY l.ticker ORDER BY t.created_ts DESC) = 1
),
db_end AS (SELECT max(created_time) AS ts FROM trades),
inferred AS (
    SELECT fp.ticker,
           split_part(fp.ticker, '-', 1) AS series_ticker,
           fp.last_time AS settle_time,
           CASE WHEN fp.final_yes <= 2  THEN 'no'
                WHEN fp.final_yes >= 98 THEN 'yes' END AS inferred_result
    FROM final_price fp
    INNER JOIN db_end de ON TRUE
    WHERE (fp.final_yes <= 2 OR fp.final_yes >= 98)
      AND epoch(de.ts) - epoch(fp.last_time) >= 3600
),
-- For each (ticker, date), find overnight start and end prices in [0,6) UTC
overnight AS (
    SELECT
        t.ticker,
        CAST(t.created_time AS DATE)                     AS trade_date,
        arg_min(t.yes_price_cents, t.created_time)       AS night_open_price,
        min(t.created_time)                              AS night_open_time,
        arg_max(t.yes_price_cents, t.created_time)       AS night_close_price,
        max(t.created_time)                              AS night_close_time,
        sum(t.count)                                     AS night_volume
    FROM trades t
    INNER JOIN inferred i ON t.ticker = i.ticker
    WHERE EXTRACT(HOUR FROM t.created_time) < 6
      AND t.created_time >= ?::TIMESTAMP
      AND t.created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
    GROUP BY t.ticker, trade_date
    HAVING count(*) >= 2
),
-- Keep only nights with |move| > 10¢
big_move AS (
    SELECT *, (night_close_price - night_open_price) AS night_delta
    FROM overnight
    WHERE ABS(night_close_price - night_open_price) > 10
),
-- For each (ticker, date), find the first trade in 13:00-17:00 UTC = the entry
entry_raw AS (
    SELECT
        bm.ticker,
        bm.trade_date,
        bm.night_open_price, bm.night_close_price, bm.night_delta,
        bm.night_volume,
        t.created_time                       AS entry_time,
        t.yes_price_cents                    AS entry_yes_price,
        t.created_ts                         AS entry_ts,
        i.series_ticker, i.settle_time, i.inferred_result
    FROM big_move bm
    INNER JOIN trades t
        ON t.ticker = bm.ticker
       AND CAST(t.created_time AS DATE) = bm.trade_date
       AND EXTRACT(HOUR FROM t.created_time) BETWEEN 13 AND 17
    INNER JOIN inferred i ON bm.ticker = i.ticker
    QUALIFY row_number() OVER (PARTITION BY bm.ticker, bm.trade_date
                               ORDER BY t.created_time, t.created_ts) = 1
),
-- One entry per ticker (the FIRST qualifying date) so we don't double-count
first_entry AS (
    SELECT *
    FROM entry_raw
    QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY entry_time) = 1
),
-- Exit candidates: half-reversion within the US window OR 21:00 UTC last trade
exit_data AS (
    SELECT
        fe.ticker,
        -- If night_delta > 0 (UP move), we bought NO → exit at first yes ≤ night_open + delta/2
        min(t.created_time) FILTER (
            WHERE fe.night_delta > 0
              AND t.yes_price_cents <= fe.night_open_price + fe.night_delta / 2
        )                                              AS halfrev_time_no,
        arg_min(t.yes_price_cents, t.created_time) FILTER (
            WHERE fe.night_delta > 0
              AND t.yes_price_cents <= fe.night_open_price + fe.night_delta / 2
        )                                              AS halfrev_price_no,
        -- If night_delta < 0 (DOWN move), we bought YES → exit at first yes ≥ midpoint
        min(t.created_time) FILTER (
            WHERE fe.night_delta < 0
              AND t.yes_price_cents >= fe.night_open_price + fe.night_delta / 2
        )                                              AS halfrev_time_yes,
        arg_min(t.yes_price_cents, t.created_time) FILTER (
            WHERE fe.night_delta < 0
              AND t.yes_price_cents >= fe.night_open_price + fe.night_delta / 2
        )                                              AS halfrev_price_yes,
        -- 21:00 UTC fallback: last trade ≤ 21:00 same day
        arg_max(t.yes_price_cents, t.created_time) FILTER (
            WHERE EXTRACT(HOUR FROM t.created_time) <= 21
        )                                              AS eod_price,
        max(t.created_time) FILTER (
            WHERE EXTRACT(HOUR FROM t.created_time) <= 21
        )                                              AS eod_time
    FROM first_entry fe
    INNER JOIN trades t
        ON t.ticker = fe.ticker
       AND t.created_time > fe.entry_time
       AND CAST(t.created_time AS DATE) = fe.trade_date
       AND t.created_time <= fe.settle_time
    GROUP BY fe.ticker
)
SELECT
    fe.ticker, fe.series_ticker, fe.entry_time,
    fe.entry_yes_price, fe.night_open_price, fe.night_close_price,
    fe.night_delta, fe.night_volume,
    fe.settle_time, fe.inferred_result,
    ed.halfrev_time_no, ed.halfrev_price_no,
    ed.halfrev_time_yes, ed.halfrev_price_yes,
    ed.eod_time, ed.eod_price
FROM first_entry fe
LEFT JOIN exit_data ed ON fe.ticker = ed.ticker
ORDER BY fe.entry_time
"""


class OvernightFadeStrategy(Strategy):
    """Fade overnight (00-06 UTC) >10¢ moves during US hours (13-21 UTC)."""

    needs_ticker_trades: bool = False

    def __init__(self, contracts_per_trade: float = 1.0):
        self.contracts = contracts_per_trade
        self._df: Optional[pd.DataFrame] = None

    def universe_sql(self) -> str:
        return "FALSE"

    def entry_signals(self, trades_df: pd.DataFrame) -> list[Signal]:
        if self._df is None:
            self._df = self._precompute()
        df = self._df
        signals: list[Signal] = []
        for _, row in df.iterrows():
            night_delta = int(row["night_delta"])
            entry_yes = int(row["entry_yes_price"])
            if night_delta > 0:
                # Overnight moved UP → bet for DOWN → buy NO
                direction = "no"
                entry_price = 100 - entry_yes
                hr_time = row["halfrev_time_no"]
                hr_price_yes = row["halfrev_price_no"]
                settled_exit = 100 if row["inferred_result"] == "no" else 0
            else:
                direction = "yes"
                entry_price = entry_yes
                hr_time = row["halfrev_time_yes"]
                hr_price_yes = row["halfrev_price_yes"]
                settled_exit = 100 if row["inferred_result"] == "yes" else 0

            if pd.notna(hr_time):
                exit_time = hr_time
                exit_price = int(100 - hr_price_yes) if direction == "no" else int(hr_price_yes)
                exit_reason = "half_reversion"
            elif pd.notna(row["eod_time"]):
                exit_time = row["eod_time"]
                eod = row["eod_price"]
                exit_price = int(100 - eod) if direction == "no" else int(eod)
                exit_reason = "eod_21utc"
            else:
                exit_time = row["settle_time"]
                exit_price = settled_exit
                exit_reason = "settled"

            if entry_price <= 0 or entry_price >= 100:
                continue

            signals.append(Signal(
                ticker=str(row["ticker"]),
                direction=direction,
                signal_time=row["entry_time"],
                signal_price_cents=entry_price,
                contracts=self.contracts,
                metadata={
                    "series_ticker":  str(row["series_ticker"]),
                    "exit_time":      exit_time,
                    "exit_price":     exit_price,
                    "exit_reason":    exit_reason,
                    "night_delta":    night_delta,
                    "night_volume":   float(row["night_volume"]),
                },
            ))
        return signals

    def exit_signal(
        self,
        position: Position,
        ticker_trades: pd.DataFrame,
        settlement: Optional[dict],
    ) -> Optional[Exit]:
        meta = position.metadata
        if meta.get("exit_time") is None or meta.get("exit_price") is None:
            return None
        return Exit(
            exit_time=meta["exit_time"],
            exit_price_cents=int(meta["exit_price"]),
            reason=meta.get("exit_reason", "unknown"),
        )

    def _precompute(self) -> pd.DataFrame:
        assert self.con is not None and self.start_date and self.end_date
        sd, ed = self.start_date.isoformat(), self.end_date.isoformat()
        log.info("OvernightFade: precomputing (%s → %s) …", sd, ed)
        df = self.con.execute(_PRECOMPUTE_SQL, [sd, ed, sd, ed]).df()
        log.info("  %d entries.", len(df))
        return df
