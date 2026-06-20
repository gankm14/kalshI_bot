"""
PreSettlementConvergenceStrategy — ride the convergence in the final 15 minutes.

Entry: in the final 15 minutes of a market's life, take the first trade where:
  - yes_price_cents BETWEEN 90 AND 99 → buy YES at that price (market leans YES;
    bet it actually settles YES)
  - yes_price_cents BETWEEN  1 AND 10 → buy NO  at no_price_cents (market leans
    NO; bet it actually settles NO)

In both cases we're paying 90–99¢ for the leg the market expects to win and
collecting the 1-10¢ premium when settlement confirms it.

Exit: hold to inferred settlement. Win if direction matches; lose otherwise.

⚠️  The "final 15 minutes" window relies on inferred settle_time (final-trade
proxy + 1h inactivity). At live trade time we wouldn't know which trades are
within 15min of close, so this filter is partly hindsight-dependent. The
direction of bias is *modest* — many markets see their last trade ≈ close.
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from analysis.backtest.signals import Exit, Position, Signal
from analysis.backtest.strategy import Strategy

log = logging.getLogger("backtest.presettlement")

_PRECOMPUTE_SQL = """
WITH
last_ts AS (
    SELECT ticker, max(created_time) AS last_time
    FROM trades
    WHERE created_time >= ?::TIMESTAMP
      AND created_time <  (?::DATE + INTERVAL 1 DAY + INTERVAL 14 DAY)::TIMESTAMP
    GROUP BY ticker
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
-- All trades within 15 min of inferred settle that meet either entry condition
window_trades AS (
    SELECT
        t.ticker,
        t.created_time                    AS trade_time,
        t.created_ts                      AS trade_ts,
        t.yes_price_cents,
        t.no_price_cents,
        i.series_ticker,
        i.settle_time,
        i.inferred_result,
        CASE
            WHEN t.yes_price_cents BETWEEN 90 AND 99 THEN 'yes'
            WHEN t.yes_price_cents BETWEEN  1 AND 10 THEN 'no'
        END AS entry_direction
    FROM trades t
    INNER JOIN inferred i ON t.ticker = i.ticker
    WHERE t.created_time >= ?::TIMESTAMP
      AND t.created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
      AND epoch(i.settle_time) - epoch(t.created_time) BETWEEN 0 AND 900
      AND (
          t.yes_price_cents BETWEEN 90 AND 99
          OR t.yes_price_cents BETWEEN 1 AND 10
      )
),
-- First qualifying trade per ticker
first_entry AS (
    SELECT *
    FROM window_trades
    QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY trade_time, trade_ts) = 1
)
SELECT
    ticker, series_ticker, trade_time AS entry_time,
    yes_price_cents, no_price_cents,
    entry_direction, settle_time, inferred_result,
    CAST(epoch(settle_time) - epoch(trade_time) AS BIGINT) AS secs_to_settle
FROM first_entry
ORDER BY entry_time
"""


class PreSettlementConvergenceStrategy(Strategy):
    """Buy convergence-defying YES (90–99¢) or NO (1–10¢) in the final 15 min."""

    needs_ticker_trades: bool = False

    def __init__(
        self,
        window_secs: int = 900,         # 15 min
        yes_lo: int = 90, yes_hi: int = 99,
        no_lo:  int =  1, no_hi:  int = 10,
        contracts_per_trade: float = 1.0,
    ):
        # Note: bounds are baked into the SQL constants above; constructor kept for
        # documentation only and exposed for the runner to record.
        self.window_secs = window_secs
        self.yes_range   = (yes_lo, yes_hi)
        self.no_range    = (no_lo,  no_hi)
        self.contracts   = contracts_per_trade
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
            if direction == "yes":
                entry_price = int(row["yes_price_cents"])
                # WIN if settles YES (price → 100), LOSS if NO (price → 0)
                exit_price  = 100 if row["inferred_result"] == "yes" else 0
                exit_reason = "settled_yes" if row["inferred_result"] == "yes" else "settled_no"
            else:  # 'no'
                entry_price = int(row["no_price_cents"])
                exit_price  = 100 if row["inferred_result"] == "no"  else 0
                exit_reason = "settled_no" if row["inferred_result"] == "no" else "settled_yes"

            signals.append(Signal(
                ticker=str(row["ticker"]),
                direction=direction,
                signal_time=row["entry_time"],
                signal_price_cents=entry_price,
                contracts=self.contracts,
                metadata={
                    "series_ticker":   str(row["series_ticker"]),
                    "exit_time":       row["settle_time"],
                    "exit_price":      exit_price,
                    "exit_reason":     exit_reason,
                    "secs_to_settle":  int(row["secs_to_settle"]),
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
        log.info("PreSettlement: precomputing (%s → %s) …", sd, ed)
        df = self.con.execute(_PRECOMPUTE_SQL, [sd, ed, sd, ed]).df()
        log.info("  %d entries.", len(df))
        return df
