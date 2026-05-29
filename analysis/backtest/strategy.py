"""Abstract base class for all backtest strategies."""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from typing import TYPE_CHECKING, Optional

import pandas as pd

if TYPE_CHECKING:
    import duckdb
    from .signals import Exit, Position, Signal


class Strategy(ABC):
    """
    Base class for Kalshi backtest strategies.

    The backtester sets `strategy.con` before calling any method so strategies
    can issue their own DuckDB queries for precomputation.

    Lifecycle:
      1. Backtester sets con, start_date, end_date, train_end_date.
      2. Calls entry_signals(trades_df) once with all relevant trades.
      3. Calls exit_signal(position, ticker_trades, settlement) per position.
    """

    con: "duckdb.DuckDBPyConnection | None" = None
    start_date: "Optional[date]" = None
    end_date: "Optional[date]" = None

    # Subclasses set this to False to skip loading per-ticker trade streams
    # (avoids O(positions) table scans when the strategy only needs settlement data).
    needs_ticker_trades: bool = False

    @abstractmethod
    def universe_sql(self) -> str:
        """
        SQL fragment for a WHERE clause that pre-filters the trades table.

        The backtester runs:
            SELECT ... FROM trades WHERE ({universe_sql()}) AND created_time BETWEEN ...

        Return 'TRUE' to include all trades (not recommended for large datasets).

        Example:
            "ticker IN (SELECT ticker FROM markets WHERE result IN ('yes', 'no'))"
        """

    @abstractmethod
    def entry_signals(self, trades_df: pd.DataFrame) -> "list[Signal]":
        """
        Analyse trades_df and return a list of entry signals.

        trades_df contains all trades satisfying universe_sql() within the
        backtest date range, sorted chronologically.  It has at minimum:
            ticker, yes_price_cents, no_price_cents, count, created_time

        Return at most one signal per ticker (the first qualifying entry).
        """

    @abstractmethod
    def exit_signal(
        self,
        position: "Position",
        ticker_trades: pd.DataFrame,
        settlement: "Optional[dict]",
    ) -> "Optional[Exit]":
        """
        Decide whether to close *position*.

        Args:
            position:      The open position.
            ticker_trades: All trades for position.ticker from entry_time onward.
                           Empty DataFrame if needs_ticker_trades is False.
            settlement:    {'result': 'yes'|'no'|'scalar', 'time': datetime}
                           if the market has settled, else None.

        Return an Exit to close the position, or None to hold.
        Positions with no exit (unsettled, no stop triggered) are excluded
        from BacktestResult and counted as "open at end of window".
        """
