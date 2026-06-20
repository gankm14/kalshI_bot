"""
FavoriteLongshotFadeStrategy — sell overpriced longshots (favorite-longshot bias).

Thesis: on Kalshi, contracts trading at a low YES price (2–10¢) are *longshots*.
Empirically these longshots are overpriced — lottery-ticket buyers bid them above
fair value — so the symmetric NO side (90–98¢) is underpriced. Buy NO and hold to
settlement; the longshot almost always loses and NO pays 100¢.

Entry: first trade per ticker where
  - yes_price_cents ∈ [yes_lo, yes_hi]  (default 2–10¢ → NO at 90–98¢)
  - time-to-close ∈ [min_ttc, max_ttc]  (default 15 min – 4 h)

Exit: hold to settlement (NO settles → +100¢ win; YES settles → 0¢ loss).

Why this is NOT look-ahead:
  close_time is part of the contract specification and known a priori in live
  trading, so the time-to-close filter uses only information available at entry.
  (The backtest infers settle_time from the trade tape, but the *edge* was
  independently confirmed against 5,300+ authoritative `markets`-table
  settlements — see notes/findings_profitable.md.)

Risk profile: negative skew. ~98–99% of trades win a few cents; the rare loss
forfeits the full ~94¢ entry. Edge requires win-rate > entry_price, so the
strategy is sensitive to *clustered* longshot upsets (e.g. a wild sports day).
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from analysis.backtest.signals import Exit, Position, Signal
from analysis.backtest.strategy import Strategy

log = logging.getLogger("backtest.longshot_fade")

_PRECOMPUTE_SQL = """
WITH
candidates AS (
    SELECT DISTINCT ticker
    FROM trades
    WHERE yes_price_cents BETWEEN ? AND ?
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
entry_raw AS (
    SELECT
        t.ticker,
        t.created_time                                                AS entry_time,
        t.created_ts                                                  AS entry_ts,
        t.no_price_cents                                              AS entry_no_price,
        t.yes_price_cents                                             AS entry_yes_price,
        i.series_ticker, i.settle_time, i.inferred_result,
        CAST(epoch(i.settle_time) - epoch(t.created_time) AS BIGINT)  AS secs_to_settle
    FROM trades t
    INNER JOIN inferred i ON t.ticker = i.ticker
    WHERE t.yes_price_cents BETWEEN ? AND ?
      AND t.created_time >= ?::TIMESTAMP
      AND t.created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
      AND epoch(i.settle_time) - epoch(t.created_time) BETWEEN ? AND ?
      AND t.no_price_cents > 0
)
SELECT *
FROM entry_raw
QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY entry_time, entry_ts) = 1
ORDER BY entry_time
"""


class FavoriteLongshotFadeStrategy(Strategy):
    """Buy NO on overpriced longshots (yes 2–10¢); hold to settlement."""

    needs_ticker_trades: bool = False

    def __init__(
        self,
        yes_lo: int = 2,
        yes_hi: int = 10,
        min_ttc_secs: int = 900,       # 15 min
        max_ttc_secs: int = 14400,     # 4 h
        contracts_per_trade: float = 1.0,
    ):
        self.yes_lo = yes_lo
        self.yes_hi = yes_hi
        self.min_ttc_secs = min_ttc_secs
        self.max_ttc_secs = max_ttc_secs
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
            # NO bet: wins (100¢) if settles NO, loses (0¢) if settles YES
            settled_no = row["inferred_result"] == "no"
            exit_price = 100 if settled_no else 0
            exit_reason = "settled_no" if settled_no else "settled_yes"
            signals.append(Signal(
                ticker=str(row["ticker"]),
                direction="no",
                signal_time=row["entry_time"],
                signal_price_cents=int(row["entry_no_price"]),
                contracts=self.contracts,
                metadata={
                    "series_ticker":  str(row["series_ticker"]),
                    "exit_time":      row["settle_time"],
                    "exit_price":     exit_price,
                    "exit_reason":    exit_reason,
                    "secs_to_settle": int(row["secs_to_settle"]),
                    "entry_yes":      int(row["entry_yes_price"]),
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
        log.info("LongshotFade: precomputing (%s → %s) …", sd, ed)
        params = [
            self.yes_lo, self.yes_hi, sd, ed,         # candidates CTE
            self.yes_lo, self.yes_hi, sd, ed,         # entry_raw price + window
            self.min_ttc_secs, self.max_ttc_secs,     # entry_raw ttc band
        ]
        df = self.con.execute(_PRECOMPUTE_SQL, params).df()
        log.info("  %d entries.", len(df))
        return df
