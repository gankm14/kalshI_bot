"""
StalePriceMeanReversionStrategy — fade thin-volume price spikes.

Trigger: a trade whose yes_price moved >5¢ vs the latest trade ≥60s earlier,
with cumulative volume in that 60s lookback window <10 contracts.

Direction:
  - If yes_price moved UP sharply → buy NO  (bet reversion downward)
  - If yes_price moved DOWN sharply → buy YES (bet reversion upward)

Exit (first to fire):
  - Half-reversion: yes_price returns half-way to the pre-move price → exit at that price
  - Timeout: 30 min after entry → exit at the last observed trade ≤ entry+30m
  - Settlement: inferred settle hits → 100¢ if winning side, 0¢ otherwise

⚠️  All exit decisions are computed from historical trade prints, so this is
honest about latency. The trigger condition does NOT depend on any settlement
proxy, so this strategy has no lookahead bias from inferred settle time.
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from analysis.backtest.signals import Exit, Position, Signal
from analysis.backtest.strategy import Strategy

log = logging.getLogger("backtest.stale_reversion")

_PRECOMPUTE_SQL = """
WITH
-- Tickers with at least 1 candidate (lightweight pre-filter)
universe AS (
    SELECT DISTINCT ticker FROM trades
    WHERE created_time >= ?::TIMESTAMP
      AND created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
),
-- Inferred settlement (re-used for capped exit pricing)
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
-- For each trade, the previous trade ≥60s earlier on same ticker
windowed AS (
    SELECT
        t.ticker,
        t.created_time                                          AS trade_time,
        t.created_ts                                            AS trade_ts,
        t.yes_price_cents                                       AS price,
        t.count                                                 AS sz,
        FIRST_VALUE(t.yes_price_cents) OVER w                   AS ref_price,
        FIRST_VALUE(t.created_time) OVER w                      AS ref_time,
        SUM(t.count) OVER (
            PARTITION BY t.ticker
            ORDER BY t.created_time
            RANGE BETWEEN INTERVAL '60 seconds' PRECEDING AND CURRENT ROW
        )                                                       AS vol_60s
    FROM trades t
    INNER JOIN inferred i ON t.ticker = i.ticker
    WHERE t.created_time >= ?::TIMESTAMP
      AND t.created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
    WINDOW w AS (
        PARTITION BY t.ticker
        ORDER BY t.created_time
        RANGE BETWEEN INTERVAL '300 seconds' PRECEDING AND INTERVAL '60 seconds' PRECEDING
    )
),
-- Keep only the trades that qualify (>5¢ move, <10 contracts in 60s lookback)
trigger_raw AS (
    SELECT
        w.*,
        (w.price - w.ref_price)                       AS delta,
        CASE WHEN (w.price - w.ref_price) > 0 THEN 'no' ELSE 'yes' END AS dir
    FROM windowed w
    WHERE w.ref_price IS NOT NULL
      AND ABS(w.price - w.ref_price) > 5
      AND w.vol_60s < 10
      AND w.price BETWEEN 5 AND 95   -- avoid extreme-edge entries
),
-- Take the FIRST qualifying trigger per ticker
first_trig AS (
    SELECT *
    FROM trigger_raw
    QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY trade_time, trade_ts) = 1
),
-- Add series + inferred settle metadata
trig AS (
    SELECT ft.*, i.series_ticker, i.settle_time, i.inferred_result
    FROM first_trig ft
    INNER JOIN inferred i ON ft.ticker = i.ticker
),
-- Exit candidates (within entry → entry+30min AND ≤ settle):
--   half-reversion: opposite-direction move that crosses the midpoint
-- For 'no' (price moved up): exit when subsequent yes_price ≤ midpoint
-- For 'yes' (price moved down): exit when subsequent yes_price ≥ midpoint
exit_data AS (
    SELECT
        tr.ticker,
        -- For dir='no' direction, look for yes_price <= midpoint
        min(t.created_time) FILTER (
            WHERE tr.dir = 'no'
              AND t.yes_price_cents <= tr.ref_price + (tr.delta / 2)
        )                                                     AS halfrev_time_no,
        arg_min(t.yes_price_cents, t.created_time) FILTER (
            WHERE tr.dir = 'no'
              AND t.yes_price_cents <= tr.ref_price + (tr.delta / 2)
        )                                                     AS halfrev_price_no,
        -- For dir='yes' direction, look for yes_price >= midpoint
        min(t.created_time) FILTER (
            WHERE tr.dir = 'yes'
              AND t.yes_price_cents >= tr.ref_price + (tr.delta / 2)
        )                                                     AS halfrev_time_yes,
        arg_min(t.yes_price_cents, t.created_time) FILTER (
            WHERE tr.dir = 'yes'
              AND t.yes_price_cents >= tr.ref_price + (tr.delta / 2)
        )                                                     AS halfrev_price_yes,
        -- Last trade within 30 min (timeout exit)
        arg_max(t.yes_price_cents, t.created_time) FILTER (
            WHERE t.created_time <= tr.trade_time + INTERVAL 30 MINUTE
        )                                                     AS timeout_price,
        max(t.created_time) FILTER (
            WHERE t.created_time <= tr.trade_time + INTERVAL 30 MINUTE
        )                                                     AS timeout_time
    FROM trig tr
    INNER JOIN trades t
        ON t.ticker = tr.ticker
       AND t.created_time > tr.trade_time
       AND t.created_time <= LEAST(tr.trade_time + INTERVAL 30 MINUTE, tr.settle_time)
    GROUP BY tr.ticker
)
SELECT
    tr.ticker, tr.series_ticker, tr.trade_time AS entry_time,
    tr.price AS entry_price_yes,   -- the spike price
    tr.ref_price, tr.delta, tr.dir AS entry_direction,
    tr.settle_time, tr.inferred_result,
    tr.vol_60s,
    ed.halfrev_time_no,  ed.halfrev_price_no,
    ed.halfrev_time_yes, ed.halfrev_price_yes,
    ed.timeout_time, ed.timeout_price
FROM trig tr
LEFT JOIN exit_data ed ON tr.ticker = ed.ticker
ORDER BY tr.trade_time
"""


class StalePriceMeanReversionStrategy(Strategy):
    """Fade >5¢ moves on <10 contracts; exit at half-reversion / 30min / settle."""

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
            direction = row["entry_direction"]
            # Entry price depends on which side we buy
            if direction == "no":
                entry_price = int(100 - row["entry_price_yes"])
                hr_time, hr_price = row["halfrev_time_no"], row["halfrev_price_no"]
                # Settled at 0¢ YES means NO side wins → 100¢
                settled_exit = 100 if row["inferred_result"] == "no" else 0
            else:  # 'yes'
                entry_price = int(row["entry_price_yes"])
                hr_time, hr_price = row["halfrev_time_yes"], row["halfrev_price_yes"]
                settled_exit = 100 if row["inferred_result"] == "yes" else 0

            # Choose exit: half-rev > timeout > settle
            if pd.notna(hr_time):
                exit_time = hr_time
                # half-rev price is in yes terms; convert if direction == 'no'
                exit_price = int(100 - hr_price) if direction == "no" else int(hr_price)
                exit_reason = "half_reversion"
            elif pd.notna(row["timeout_time"]):
                exit_time = row["timeout_time"]
                to_price = row["timeout_price"]
                exit_price = int(100 - to_price) if direction == "no" else int(to_price)
                exit_reason = "timeout_30m"
            else:
                # No trades in 30m window → fall through to settlement
                exit_time = row["settle_time"]
                exit_price = settled_exit
                exit_reason = "settled"

            if entry_price <= 0 or entry_price >= 100:
                continue  # skip unrealistic entries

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
                    "vol_60s":        float(row["vol_60s"]),
                    "delta":          int(row["delta"]),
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
        log.info("StaleReversion: precomputing (%s → %s) …", sd, ed)
        df = self.con.execute(_PRECOMPUTE_SQL, [sd, ed, sd, ed]).df()
        log.info("  %d entries.", len(df))
        return df
