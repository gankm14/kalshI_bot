"""
CrossStrikeBTCStrategy — detect probability-ordering violations across BTC strike markets.

For a Kalshi BTC market `KXBTC-<window>-B<strike>` ("BTC settles above $strike at
window close"), YES probability must be monotonically *decreasing* in strike:

    yes_price(strike_low) ≥ yes_price(strike_high)

When that ordering is violated (lower strike trading CHEAPER than a higher
strike in the same window), the lower-strike YES is mispriced; buy it.

Implementation
--------------
1. Extract every KXBTC (hourly strikes) trade in the date window.
2. For each (window_id, strike) pair, forward-fill a yes_price snapshot at
   each trade event.
3. At every event, compare the just-updated strike's price to the prevailing
   prices of the OTHER strikes in the same window. If the comparison violates
   monotonic ordering, signal a buy on the cheaper strike.
4. Take the FIRST violation per ticker. Hold to inferred settlement.

⚠️  Realism caveats:
- Uses trade prints, not the order book. Real fills may be at quoted prices,
  not last-trade prices.
- Violations need to be persistent enough that a market-taking buy hits the
  ask; a stale last-trade may already be lifted by the time we'd react.
- KXBTC15M markets do not have multi-strike windows in this DB (they're
  binary "minute marker" markets); we only trade KXBTC (hourly).
"""
from __future__ import annotations

import logging
import re
from typing import Optional

import pandas as pd

from analysis.backtest.signals import Exit, Position, Signal
from analysis.backtest.strategy import Strategy

log = logging.getLogger("backtest.cross_strike_btc")

# Strikes look like 'B<digits>' or 'T<digits>' (e.g., B67450, T80499.99).
_STRIKE_RE = re.compile(r"^[BT](\d+(?:\.\d+)?)$")


def _parse_strike(strike_raw: str) -> Optional[float]:
    """Parse the strike segment of a ticker (e.g., 'B67450', 'T80499.99')."""
    if not strike_raw:
        return None
    m = _STRIKE_RE.match(strike_raw)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


_PRECOMPUTE_SQL = """
WITH
btc_trades AS (
    SELECT
        ticker,
        yes_price_cents,
        created_time,
        created_ts,
        split_part(ticker, '-', 2) AS window_id,
        split_part(ticker, '-', 3) AS strike_raw
    FROM trades
    WHERE split_part(ticker, '-', 1) = 'KXBTC'
      AND created_time >= ?::TIMESTAMP
      AND created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
      AND yes_price_cents BETWEEN 1 AND 99   -- skip 0/100¢ (already-settled prints)
),
candidates AS (
    SELECT DISTINCT ticker FROM btc_trades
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
           fp.last_time AS settle_time,
           CASE WHEN fp.final_yes <= 2  THEN 'no'
                WHEN fp.final_yes >= 98 THEN 'yes' END AS inferred_result
    FROM final_price fp
    INNER JOIN db_end de ON TRUE
    WHERE (fp.final_yes <= 2 OR fp.final_yes >= 98)
      AND epoch(de.ts) - epoch(fp.last_time) >= 3600
)
SELECT bt.ticker, bt.yes_price_cents, bt.created_time, bt.created_ts,
       bt.window_id, bt.strike_raw,
       i.settle_time, i.inferred_result
FROM btc_trades bt
INNER JOIN inferred i ON bt.ticker = i.ticker
ORDER BY bt.window_id, bt.created_time, bt.created_ts
"""


class CrossStrikeBTCStrategy(Strategy):
    """Buy YES on KXBTC strike markets that violate monotonic-ordering vs neighbors."""

    needs_ticker_trades: bool = False

    def __init__(
        self,
        snapshot_lookback_secs: int = 300,   # 5 min — how stale a neighbor price can be
        min_violation_cents: int = 1,        # minimum mispricing to trade
        contracts_per_trade: float = 1.0,
    ):
        self.snapshot_lookback_secs = snapshot_lookback_secs
        self.min_violation_cents = min_violation_cents
        self.contracts = contracts_per_trade
        self._df: Optional[pd.DataFrame] = None

    def universe_sql(self) -> str:
        return "FALSE"

    def entry_signals(self, trades_df: pd.DataFrame) -> list[Signal]:
        if self._df is None:
            self._df = self._build_signal_table()
        df = self._df
        signals: list[Signal] = []
        for _, row in df.iterrows():
            settled_yes = row["inferred_result"] == "yes"
            exit_price = 100 if settled_yes else 0
            exit_reason = "settled_yes" if settled_yes else "settled_no"

            entry_price = int(row["entry_yes_price"])
            if entry_price <= 0 or entry_price >= 100:
                continue

            signals.append(Signal(
                ticker=str(row["ticker"]),
                direction="yes",
                signal_time=row["entry_time"],
                signal_price_cents=entry_price,
                contracts=self.contracts,
                metadata={
                    "series_ticker":     "KXBTC",
                    "exit_time":         row["settle_time"],
                    "exit_price":        exit_price,
                    "exit_reason":       exit_reason,
                    "window_id":         str(row["window_id"]),
                    "strike":            float(row["strike"]),
                    "violation_cents":   int(row["violation_cents"]),
                    "neighbor_ticker":   str(row["neighbor_ticker"]),
                    "neighbor_strike":   float(row["neighbor_strike"]),
                    "neighbor_yes":      int(row["neighbor_yes"]),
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

    def _build_signal_table(self) -> pd.DataFrame:
        assert self.con is not None and self.start_date and self.end_date
        sd, ed = self.start_date.isoformat(), self.end_date.isoformat()
        log.info("CrossStrikeBTC: loading trades (%s → %s) …", sd, ed)
        raw = self.con.execute(_PRECOMPUTE_SQL, [sd, ed]).df()
        log.info("  %d KXBTC trades with inferred settlement.", len(raw))

        if raw.empty:
            return pd.DataFrame()

        raw["strike"] = raw["strike_raw"].map(_parse_strike)
        raw = raw.dropna(subset=["strike"]).copy()
        raw["strike"] = raw["strike"].astype(float)
        raw["created_time"] = pd.to_datetime(raw["created_time"])
        raw["epoch"] = raw["created_time"].astype("int64") // 10**9

        # For each (window, strike), keep the latest yes_price up to each event.
        # We need to detect: at each trade T, is there a higher strike with a
        # higher yes_price than T's strike (within snapshot lookback)?
        out_rows: list[dict] = []
        seen_ticker: set[str] = set()
        lookback = self.snapshot_lookback_secs

        for window_id, grp in raw.groupby("window_id", sort=False):
            grp = grp.sort_values(["created_time", "created_ts"]).reset_index(drop=True)
            # For each strike in this window, maintain "current price + timestamp"
            current: dict[float, dict] = {}  # strike → {yes, ts, ticker}
            for r in grp.itertuples(index=False):
                strike = r.strike
                ts = r.epoch
                yes = int(r.yes_price_cents)

                # Drop stale neighbors
                for s, st in list(current.items()):
                    if ts - st["ts"] > lookback:
                        current.pop(s, None)

                ticker = r.ticker
                if ticker not in seen_ticker:
                    # Check violation: any higher strike currently at higher yes price?
                    best_violation = 0
                    best_neighbor: Optional[dict] = None
                    for s, st in current.items():
                        if s == strike:
                            continue
                        # Lower strike's yes_price should be ≥ higher strike's yes_price.
                        # We hold ticker at `strike`, neighbor at `s`.
                        # If strike < s (we are LOWER), expect yes >= neighbor.yes.
                        # Violation when yes < neighbor.yes.
                        if strike < s and yes < st["yes"]:
                            diff = st["yes"] - yes
                            if diff > best_violation:
                                best_violation = diff
                                best_neighbor = {"ticker": st["ticker"],
                                                 "strike": s, "yes": st["yes"]}
                    if best_violation >= self.min_violation_cents and best_neighbor:
                        out_rows.append({
                            "ticker":           ticker,
                            "entry_time":       r.created_time,
                            "entry_yes_price":  yes,
                            "window_id":        window_id,
                            "strike":           strike,
                            "settle_time":      r.settle_time,
                            "inferred_result":  r.inferred_result,
                            "violation_cents":  best_violation,
                            "neighbor_ticker":  best_neighbor["ticker"],
                            "neighbor_strike":  best_neighbor["strike"],
                            "neighbor_yes":     best_neighbor["yes"],
                        })
                        # Only mark seen once a real violation fires — first trade is
                        # typically 1¢ on every strike, which has no violation.
                        seen_ticker.add(ticker)

                # Update current price for this strike
                current[strike] = {"yes": yes, "ts": ts, "ticker": ticker}

        out = pd.DataFrame(out_rows)
        log.info("  %d violation signals.", len(out))
        return out
