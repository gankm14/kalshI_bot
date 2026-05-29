"""
BuyAndHoldNoStrategy — buys NO when yes_price first reaches THRESHOLD, holds to settlement.

Two settlement modes
--------------------
use_inferred_settlement=False (default off)
    Uses only the markets metadata table (result IN ('yes','no')).
    Fast; limited to ~50K markets in DB.

use_inferred_settlement=True
    Infers settlement from price convergence in the trades table:
      - final yes_price ≤ 2¢  → settled NO  (exit at 100¢)
      - final yes_price ≥ 98¢ → settled YES (exit at 0¢)
    Requires ≥1h of inactivity between the last trade and the DB's max timestamp.
    Expands the sample from ~57 trades to ~250K+.
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from analysis.backtest.signals import Exit, Position, Signal
from analysis.backtest.strategy import Strategy

log = logging.getLogger("backtest.buy_no_at_95")


class BuyAndHoldNoStrategy(Strategy):
    """
    Buy NO when yes_price first reaches `threshold` cents; hold to settlement.
    """

    needs_ticker_trades: bool = False

    def __init__(
        self,
        threshold_cents: int = 95,
        contracts_per_trade: float = 100.0,
        use_inferred_settlement: bool = True,
    ):
        self.threshold = threshold_cents
        self.contracts = contracts_per_trade
        self.use_inferred_settlement = use_inferred_settlement

    def universe_sql(self) -> str:
        if self.use_inferred_settlement:
            # Signals are generated entirely in _precompute_inferred(); skip normal load.
            return "FALSE"
        return (
            f"yes_price_cents >= {self.threshold - 2} "
            f"AND ticker IN (SELECT ticker FROM markets WHERE result IN ('yes','no'))"
        )

    def entry_signals(self, trades_df: pd.DataFrame) -> list[Signal]:
        if self.use_inferred_settlement:
            return self._precompute_inferred()

        if trades_df.empty:
            return []
        above = trades_df[trades_df["yes_price_cents"] >= self.threshold].copy()
        if above.empty:
            return []

        first_idx = above.groupby("ticker")["created_time"].idxmin()
        entries = above.loc[first_idx].copy()

        signals = []
        for _, row in entries.iterrows():
            no_price = int(row["no_price_cents"])
            if no_price <= 0:
                continue
            signals.append(Signal(
                ticker=str(row["ticker"]),
                direction="no",
                signal_time=row["created_time"],
                signal_price_cents=no_price,
                contracts=self.contracts,
            ))
        return signals

    def exit_signal(
        self,
        position: Position,
        ticker_trades: pd.DataFrame,
        settlement: Optional[dict],
    ) -> Optional[Exit]:
        # Prefer authoritative markets-table settlement
        if settlement is not None:
            result = (settlement.get("result") or "").lower()
            settle_time = settlement.get("time")
            if result == "no":
                exit_price = 100
            elif result == "yes":
                exit_price = 0
            else:
                return None
            if settle_time is None:
                return None
            return Exit(exit_time=settle_time, exit_price_cents=exit_price, reason="settlement")

        # Fall back to inferred settlement stored in position metadata
        inferred = position.metadata.get("inferred_result")
        settle_time = position.metadata.get("settle_time")
        if inferred and settle_time:
            if inferred == "no":
                exit_price = 100
            elif inferred == "yes":
                exit_price = 0
            else:
                return None
            return Exit(
                exit_time=settle_time,
                exit_price_cents=exit_price,
                reason="inferred_settlement",
            )

        return None

    # ── Inferred-settlement precomputation ─────────────────────────────────────

    def _precompute_inferred(self) -> list[Signal]:
        """
        Single SQL pass over trades to find:
          1. First trade per ticker where yes_price >= threshold (entry)
          2. Last trade per ticker overall (final price for settlement inference)
          3. Tickers where final price is extreme (≤2¢ or ≥98¢) AND inactive ≥1h

        Returns one Signal per qualifying ticker, with inferred_result and
        settle_time stored in metadata.
        """
        assert self.con is not None, "strategy.con must be set before entry_signals()"
        assert self.start_date is not None, "strategy.start_date must be set"
        assert self.end_date is not None, "strategy.end_date must be set"

        log.info(
            "Precomputing inferred settlements (threshold=%d¢, %s→%s) …",
            self.threshold, self.start_date, self.end_date,
        )

        sql = f"""
        WITH
        -- Step 1: first qualifying trade per ticker within the date window
        first_95 AS (
            SELECT ticker, min(created_time) AS entry_time
            FROM trades
            WHERE yes_price_cents >= {self.threshold}
              AND created_time >= ?::TIMESTAMP
              AND created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
            GROUP BY ticker
        ),
        -- Step 2: entry price for that first trade
        entry AS (
            SELECT f.ticker,
                   f.entry_time,
                   t.no_price_cents  AS entry_no_price,
                   t.yes_price_cents AS entry_yes_price
            FROM first_95 f
            INNER JOIN trades t
                ON t.ticker       = f.ticker
               AND t.created_time = f.entry_time
               AND t.yes_price_cents >= {self.threshold}
               AND t.no_price_cents  > 0
            QUALIFY row_number() OVER (
                PARTITION BY f.ticker ORDER BY t.created_ts
            ) = 1
        ),
        -- Step 3: most recent trade for each of those tickers (all time)
        last_ts AS (
            SELECT t.ticker, max(t.created_time) AS last_time
            FROM trades t
            INNER JOIN first_95 f ON t.ticker = f.ticker
            GROUP BY t.ticker
        ),
        -- Step 4: price at that last trade
        final AS (
            SELECT l.ticker,
                   l.last_time,
                   t.yes_price_cents AS final_yes
            FROM last_ts l
            INNER JOIN trades t
                ON t.ticker       = l.ticker
               AND t.created_time = l.last_time
            QUALIFY row_number() OVER (
                PARTITION BY l.ticker ORDER BY t.created_ts DESC
            ) = 1
        ),
        -- Step 5: DB-wide most recent timestamp (used to enforce ≥1h inactivity)
        db_end AS (
            SELECT max(created_time) AS ts FROM trades
        )
        SELECT
            e.ticker,
            split_part(e.ticker, '-', 1) AS series_ticker,
            e.entry_time,
            e.entry_no_price,
            f.last_time   AS settle_time,
            f.final_yes,
            CASE
                WHEN f.final_yes <= 2  THEN 'no'
                WHEN f.final_yes >= 98 THEN 'yes'
            END AS inferred_result
        FROM entry  e
        INNER JOIN final  f  ON e.ticker = f.ticker
        INNER JOIN db_end de ON TRUE
        WHERE e.entry_time < f.last_time                           -- must have a trade after entry
          AND (f.final_yes <= 2 OR f.final_yes >= 98)             -- price converged to extreme
          AND epoch(de.ts) - epoch(f.last_time) >= 3600           -- ≥1h inactive (proxy for settled)
        ORDER BY e.entry_time
        """

        df = self.con.execute(sql, [
            self.start_date.isoformat(),
            self.end_date.isoformat(),
        ]).df()

        log.info("  %d inferred-settled tickers found.", len(df))

        signals: list[Signal] = []
        for _, row in df.iterrows():
            signals.append(Signal(
                ticker=str(row["ticker"]),
                direction="no",
                signal_time=row["entry_time"],
                signal_price_cents=int(row["entry_no_price"]),
                contracts=self.contracts,
                metadata={
                    "series_ticker":   str(row["series_ticker"]),
                    "inferred_result": str(row["inferred_result"]),
                    "settle_time":     row["settle_time"],
                    "final_yes_cents": int(row["final_yes"]),
                },
            ))
        return signals
