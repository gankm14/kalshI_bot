"""
BuyAndHoldNoStrategy — sanity-check strategy.

Entry:  First trade where yes_price_cents >= THRESHOLD (default 95¢).
        Buy NO at the prevailing no_price_cents.
Exit:   Hold to settlement.
        - Result 'no'  → win: exit at 100¢ per NO contract
        - Result 'yes' → lose: exit at 0¢ per NO contract
        - Result 'scalar' → skipped (ambiguous payout)

Rationale: at yes ≥ 95¢ the market is pricing YES at 95%+ probability.
If the market is well-calibrated, ~5% of these resolve NO. The question
is whether extreme prices are systematically over- or under-priced.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

from analysis.backtest.signals import Exit, Position, Signal
from analysis.backtest.strategy import Strategy


class BuyAndHoldNoStrategy(Strategy):
    """
    Buy NO when yes_price first reaches `threshold` cents; hold to settlement.
    """

    needs_ticker_trades: bool = False  # settlement drives exit, no intraday data needed

    def __init__(self, threshold_cents: int = 95, contracts_per_trade: float = 100.0):
        self.threshold = threshold_cents
        self.contracts = contracts_per_trade

    def universe_sql(self) -> str:
        # Only load trades for settled tickers; pre-filter near the threshold
        # (yes_price_cents >= threshold - 2 gives a small buffer vs. strict equality).
        return (
            f"yes_price_cents >= {self.threshold - 2} "
            f"AND ticker IN (SELECT ticker FROM markets WHERE result IN ('yes','no'))"
        )

    def entry_signals(self, trades_df: pd.DataFrame) -> list[Signal]:
        if trades_df.empty:
            return []

        above = trades_df[trades_df["yes_price_cents"] >= self.threshold].copy()
        if above.empty:
            return []

        # First qualifying trade per ticker
        first_idx = above.groupby("ticker")["created_time"].idxmin()
        entries = above.loc[first_idx].copy()

        signals = []
        for _, row in entries.iterrows():
            no_price = int(row["no_price_cents"])
            if no_price <= 0:
                continue  # can't buy NO at zero cents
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
        if settlement is None:
            return None  # market not settled yet — no exit

        result = (settlement.get("result") or "").lower()
        settle_time = settlement.get("time")

        if result == "no":
            # We bet NO and NO won: full payout
            exit_price = 100
        elif result == "yes":
            # We bet NO and YES won: total loss
            exit_price = 0
        else:
            # 'scalar' or unknown: skip
            return None

        if settle_time is None:
            return None

        return Exit(
            exit_time=settle_time,
            exit_price_cents=exit_price,
            reason="settlement",
        )
