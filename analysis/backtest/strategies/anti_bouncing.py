"""
AntiBouncingStrategy — the inverse of BouncingStrategy.

Hypothesis: buy YES at ≥99¢ (equivalent to "shorting NO at ≤1¢"). Exit when YES
drops below 97¢ (price reverted — we LOSE) or at settlement (YES → +1¢ win,
NO → −99¢ loss).

If the bouncing strategy has real edge — i.e. NO@1¢ tends to bounce up rather
than settle YES — then this strategy should *lose*. It's a sanity check, not a
production candidate.

⚠️  Same lookahead bias as BouncingStrategy: the min_time_to_close filter uses
inferred settle_time. Flag accordingly.
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from analysis.backtest.signals import Exit, Position, Signal
from analysis.backtest.strategy import Strategy

log = logging.getLogger("backtest.anti_bouncing")

_PRECOMPUTE_SQL = """
WITH
candidates AS (
    SELECT DISTINCT ticker
    FROM trades
    WHERE yes_price_cents BETWEEN 99 AND 100
      AND created_time >= ?::TIMESTAMP
      AND created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
),
last_ts AS (
    SELECT t.ticker, max(t.created_time) AS last_time
    FROM trades t INNER JOIN candidates c ON t.ticker = c.ticker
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
first_trade AS (
    SELECT t.ticker, min(t.created_time) AS first_trade_time
    FROM trades t INNER JOIN inferred i ON t.ticker = i.ticker
    GROUP BY t.ticker
),
entry_raw AS (
    SELECT
        t.ticker,
        t.created_time                                                       AS entry_time,
        t.created_ts                                                         AS entry_ts,
        t.yes_price_cents                                                    AS entry_yes_price,
        i.series_ticker,
        i.settle_time,
        i.inferred_result,
        CAST(epoch(i.settle_time) - epoch(t.created_time) AS BIGINT)         AS secs_to_settle,
        CAST(epoch(t.created_time) - epoch(ft.first_trade_time) AS BIGINT)   AS market_age_secs
    FROM trades t
    INNER JOIN inferred    i  ON t.ticker = i.ticker
    INNER JOIN first_trade ft ON t.ticker = ft.ticker
    WHERE t.yes_price_cents >= 99
      AND t.created_time >= ?::TIMESTAMP
      AND t.created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
      AND epoch(i.settle_time)  - epoch(t.created_time)        > 1800
      AND epoch(t.created_time) - epoch(ft.first_trade_time)  >= 1800
),
first_entry AS (
    SELECT *
    FROM entry_raw
    QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY entry_time, entry_ts) = 1
),
-- First post-entry trade where YES dropped below 97¢ (stop-loss)
stop_data AS (
    SELECT fe.ticker,
           min(t.created_time)                                       AS stop_time,
           arg_min(t.yes_price_cents, t.created_time)                AS stop_price
    FROM first_entry fe
    INNER JOIN trades t
        ON t.ticker       = fe.ticker
       AND t.created_time > fe.entry_time
       AND t.created_time <= fe.settle_time
       AND t.yes_price_cents < 97
    GROUP BY fe.ticker
)
SELECT fe.ticker, fe.series_ticker, fe.entry_time, fe.entry_yes_price,
       fe.settle_time, fe.inferred_result,
       fe.secs_to_settle, fe.market_age_secs,
       sd.stop_time, sd.stop_price
FROM first_entry fe
LEFT JOIN stop_data sd ON fe.ticker = sd.ticker
ORDER BY fe.entry_time
"""


class AntiBouncingStrategy(Strategy):
    """Buy YES at ≥99¢; exit if YES drops below 97¢, else hold to settlement."""

    needs_ticker_trades: bool = False

    def __init__(
        self,
        entry_yes_threshold: int = 99,
        stop_yes_threshold:  int = 97,
        contracts_per_trade: float = 1.0,
    ):
        self.entry_threshold = entry_yes_threshold
        self.stop_threshold  = stop_yes_threshold
        self.contracts       = contracts_per_trade
        self._df: Optional[pd.DataFrame] = None

    def universe_sql(self) -> str:
        return "FALSE"

    def entry_signals(self, trades_df: pd.DataFrame) -> list[Signal]:
        if self._df is None:
            self._df = self._precompute()
        df = self._df
        signals: list[Signal] = []
        for _, row in df.iterrows():
            stop_time  = row.get("stop_time")
            stop_price = row.get("stop_price")
            settle_time = row["settle_time"]
            inferred = row["inferred_result"]

            if pd.notna(stop_time):
                exit_time   = stop_time
                exit_price  = int(stop_price)
                exit_reason = "stop_loss"
            else:
                exit_time   = settle_time
                # Position is on YES leg → settles at 100 (YES) or 0 (NO)
                exit_price  = 100 if inferred == "yes" else 0
                exit_reason = "settled_yes" if inferred == "yes" else "settled_no"

            signals.append(Signal(
                ticker=str(row["ticker"]),
                direction="yes",
                signal_time=row["entry_time"],
                signal_price_cents=int(row["entry_yes_price"]),
                contracts=self.contracts,
                metadata={
                    "series_ticker":   str(row["series_ticker"]),
                    "exit_time":       exit_time,
                    "exit_price":      exit_price,
                    "exit_reason":     exit_reason,
                    "secs_to_settle":  int(row["secs_to_settle"]),
                    "market_age_secs": int(row["market_age_secs"]),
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
        log.info("AntiBouncing: precomputing (%s → %s) …", sd, ed)
        df = self.con.execute(_PRECOMPUTE_SQL, [sd, ed, sd, ed]).df()
        log.info("  %d entries.", len(df))
        return df
