"""
BouncingStrategy — bets that extreme YES pricing (NO ≤ 1¢) will partially revert.

Entry: first trade per ticker where no_price_cents ≤ entry_threshold, provided:
  - market has been active ≥ min_market_age minutes (live activity, not look-ahead)
  - inferred time-to-settle > min_time_to_close hours (uses last-trade settle proxy —
    see ⚠️ note below)

Exit: whichever comes first:
  - First subsequent trade where no_price_cents ≥ exit_threshold  → WIN at that price
  - Inferred settlement NO  → WIN at 100¢
  - Inferred settlement YES → LOSS at 0¢

⚠️ Look-ahead note: min_time_to_close is approximated as (inferred_settle_time − entry_time).
At live trade time you would not know the settle time; the filter is applied in hindsight.
This selects for markets that actually lived ≥ min_time_to_close after entry, which
excludes some losses (markets that settled YES almost immediately), creating a small
upward bias. Flag accordingly when interpreting results.

Precomputation: the full analysis runs ONE SQL pass over the trades table, computing
exit times for NO thresholds 2–6 simultaneously so the parameter sweep needs no
additional DB queries.
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from analysis.backtest.signals import Exit, Position, Signal
from analysis.backtest.strategy import Strategy

log = logging.getLogger("backtest.bouncing")

# Precomputation SQL — runs once; covers all parameter combos via pandas filtering
_PRECOMPUTE_SQL = """
WITH
-- Candidates: tickers that ever traded NO ≤ 3¢ within the date window
candidates AS (
    SELECT DISTINCT ticker
    FROM trades
    WHERE no_price_cents BETWEEN 1 AND 3
      AND created_time >= ?::TIMESTAMP
      AND created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
),
-- Last trade time per candidate (across all history, for inferred settlement)
last_ts AS (
    SELECT t.ticker, max(t.created_time) AS last_time
    FROM trades t
    INNER JOIN candidates c ON t.ticker = c.ticker
    GROUP BY t.ticker
),
-- Price at last trade
final_price AS (
    SELECT l.ticker, l.last_time, t.yes_price_cents AS final_yes
    FROM last_ts l
    INNER JOIN trades t
        ON t.ticker = l.ticker AND t.created_time = l.last_time
    QUALIFY row_number() OVER (PARTITION BY l.ticker ORDER BY t.created_ts DESC) = 1
),
-- DB-wide last timestamp (inactivity anchor)
db_end AS (SELECT max(created_time) AS ts FROM trades),
-- Inferred-settled universe: extreme final price + ≥1h inactivity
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
-- First trade ever per ticker (for market-age calculation, NOT look-ahead)
first_trade AS (
    SELECT t.ticker, min(t.created_time) AS first_trade_time
    FROM trades t
    INNER JOIN inferred i ON t.ticker = i.ticker
    GROUP BY t.ticker
),
-- Entry candidates: NO 1-3¢, within window, age ≥ 30min, ≥ 30min to settle
entry_raw AS (
    SELECT
        t.ticker,
        t.created_time                                                      AS entry_time,
        t.created_ts                                                        AS entry_ts,
        t.no_price_cents                                                    AS entry_no_price,
        t.count                                                             AS entry_count,
        i.series_ticker,
        i.settle_time,
        i.inferred_result,
        CAST(epoch(i.settle_time)   - epoch(t.created_time)  AS BIGINT)    AS secs_to_settle,
        CAST(epoch(t.created_time)  - epoch(ft.first_trade_time) AS BIGINT) AS market_age_secs
    FROM trades t
    INNER JOIN inferred     i  ON t.ticker = i.ticker
    INNER JOIN first_trade  ft ON t.ticker = ft.ticker
    WHERE t.no_price_cents BETWEEN 1 AND 3
      AND t.created_time >= ?::TIMESTAMP
      AND t.created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
      AND epoch(i.settle_time)  - epoch(t.created_time)        > 1800
      AND epoch(t.created_time) - epoch(ft.first_trade_time)  >= 1800
),
-- One entry per ticker: the earliest qualifying trade
first_entry AS (
    SELECT *
    FROM entry_raw
    QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY entry_time, entry_ts) = 1
),
-- For each entry, scan post-entry trades up to settle_time and collect
-- the earliest time (and actual price) when NO first reaches each threshold 2-6.
exit_data AS (
    SELECT
        fe.ticker,
        min(t.created_time) FILTER (WHERE t.no_price_cents >= 2) AS first_exit_at_2,
        min(t.created_time) FILTER (WHERE t.no_price_cents >= 3) AS first_exit_at_3,
        min(t.created_time) FILTER (WHERE t.no_price_cents >= 4) AS first_exit_at_4,
        min(t.created_time) FILTER (WHERE t.no_price_cents >= 5) AS first_exit_at_5,
        min(t.created_time) FILTER (WHERE t.no_price_cents >= 6) AS first_exit_at_6,
        arg_min(t.no_price_cents, t.created_time) FILTER (WHERE t.no_price_cents >= 2) AS exit_price_2,
        arg_min(t.no_price_cents, t.created_time) FILTER (WHERE t.no_price_cents >= 3) AS exit_price_3,
        arg_min(t.no_price_cents, t.created_time) FILTER (WHERE t.no_price_cents >= 4) AS exit_price_4,
        arg_min(t.no_price_cents, t.created_time) FILTER (WHERE t.no_price_cents >= 5) AS exit_price_5,
        arg_min(t.no_price_cents, t.created_time) FILTER (WHERE t.no_price_cents >= 6) AS exit_price_6
    FROM first_entry fe
    INNER JOIN trades t
        ON t.ticker       = fe.ticker
        AND t.created_time > fe.entry_time
        AND t.created_time <= fe.settle_time
    GROUP BY fe.ticker
)
SELECT
    fe.ticker,
    fe.series_ticker,
    fe.entry_time,
    fe.entry_no_price,
    fe.entry_count,
    fe.settle_time,
    fe.inferred_result,
    fe.secs_to_settle,
    fe.market_age_secs,
    ed.first_exit_at_2,
    ed.first_exit_at_3,
    ed.first_exit_at_4,
    ed.first_exit_at_5,
    ed.first_exit_at_6,
    ed.exit_price_2,
    ed.exit_price_3,
    ed.exit_price_4,
    ed.exit_price_5,
    ed.exit_price_6
FROM first_entry  fe
LEFT JOIN exit_data ed ON fe.ticker = ed.ticker
ORDER BY fe.entry_time
"""


class BouncingStrategy(Strategy):
    """
    Buy NO at extreme YES prices; exit on first price reversion or settlement.
    """

    needs_ticker_trades: bool = False

    def __init__(
        self,
        entry_threshold: int   = 1,
        exit_threshold: int    = 3,
        min_market_age_min: float = 30.0,
        min_time_to_close_h: float = 1.0,
        contracts_per_trade: float = 1.0,
    ):
        self.entry_threshold          = entry_threshold
        self.exit_threshold           = exit_threshold
        self.min_market_age_secs      = int(min_market_age_min * 60)
        self.min_time_to_close_secs   = int(min_time_to_close_h * 3600)
        self.contracts                = contracts_per_trade
        self._precomputed: Optional[pd.DataFrame] = None

    def universe_sql(self) -> str:
        return "FALSE"  # entry_signals handles everything via precompute

    def entry_signals(self, trades_df: pd.DataFrame) -> list[Signal]:
        if self._precomputed is None:
            self._precomputed = self._precompute_all()
        return _signals_from_df(
            self._precomputed,
            entry_threshold        = self.entry_threshold,
            exit_threshold         = self.exit_threshold,
            min_market_age_secs    = self.min_market_age_secs,
            min_time_to_close_secs = self.min_time_to_close_secs,
            contracts              = self.contracts,
        )

    def exit_signal(
        self,
        position: Position,
        ticker_trades: pd.DataFrame,
        settlement: Optional[dict],
    ) -> Optional[Exit]:
        meta = position.metadata
        exit_price  = meta.get("exit_price")
        exit_time   = meta.get("exit_time")
        exit_reason = meta.get("exit_reason", "unknown")
        if exit_price is None or exit_time is None:
            return None
        return Exit(
            exit_time=exit_time,
            exit_price_cents=int(exit_price),
            reason=exit_reason,
        )

    # ── Precomputation ─────────────────────────────────────────────────────────

    def _precompute_all(self) -> pd.DataFrame:
        assert self.con        is not None, "strategy.con must be set"
        assert self.start_date is not None, "strategy.start_date must be set"
        assert self.end_date   is not None, "strategy.end_date must be set"

        log.info(
            "BouncingStrategy: precomputing all signals (%s → %s) …",
            self.start_date, self.end_date,
        )
        sd, ed = self.start_date.isoformat(), self.end_date.isoformat()
        df = self.con.execute(_PRECOMPUTE_SQL, [sd, ed, sd, ed]).df()
        log.info("  Precomputed %d potential entries.", len(df))
        return df


# ── Module-level helpers (reusable by the sweep script) ────────────────────────

def _signals_from_df(
    df: pd.DataFrame,
    entry_threshold: int,
    exit_threshold: int,
    min_market_age_secs: int,
    min_time_to_close_secs: int,
    contracts: float = 1.0,
) -> list[Signal]:
    """Convert precomputed DataFrame rows to Signal objects for specific params."""
    # Apply entry filters
    mask = (
        (df["entry_no_price"] <= entry_threshold) &
        (df["secs_to_settle"]   > min_time_to_close_secs) &
        (df["market_age_secs"] >= min_market_age_secs)
    )
    sub = df[mask].copy()

    col_t = f"first_exit_at_{exit_threshold}"
    col_p = f"exit_price_{exit_threshold}"

    signals: list[Signal] = []
    for _, row in sub.iterrows():
        bounce_time  = row.get(col_t)
        bounce_price = row.get(col_p)
        settle_time  = row["settle_time"]
        inferred     = row["inferred_result"]

        # Choose exit: bounce if it happened, else settlement
        if pd.notna(bounce_time):
            exit_time   = bounce_time
            exit_price  = int(bounce_price)
            exit_reason = "bounce"
        else:
            exit_time   = settle_time
            exit_price  = 100 if inferred == "no" else 0
            exit_reason = "settled_no" if inferred == "no" else "settled_yes"

        signals.append(Signal(
            ticker             = str(row["ticker"]),
            direction          = "no",
            signal_time        = row["entry_time"],
            signal_price_cents = int(row["entry_no_price"]),
            contracts          = contracts,
            metadata={
                "series_ticker":   str(row["series_ticker"]),
                "exit_time":       exit_time,
                "exit_price":      exit_price,
                "exit_reason":     exit_reason,
                "secs_to_settle":  int(row["secs_to_settle"]),
                "market_age_secs": int(row["market_age_secs"]),
                "entry_count":     int(row["entry_count"]),
            },
        ))
    return signals


def compute_trade_metrics(
    df: pd.DataFrame,
    entry_threshold: int,
    exit_threshold: int,
    min_time_to_close_secs: int,
    min_market_age_secs: int,
    train_end_ts,
    fee_rate: float = 0.07,
    contracts: float = 1.0,
) -> dict:
    """
    Pure-pandas metric computation for one parameter combo.
    Returns a dict of scalars suitable for the sweep heatmap.
    """
    col_t = f"first_exit_at_{exit_threshold}"
    col_p = f"exit_price_{exit_threshold}"

    mask = (
        (df["entry_no_price"] <= entry_threshold) &
        (df["secs_to_settle"]   > min_time_to_close_secs) &
        (df["market_age_secs"] >= min_market_age_secs)
    )
    sub = df[mask].copy()
    if sub.empty:
        return _empty_metrics()

    # Determine exit
    sub["has_bounce"]   = pd.notna(sub[col_t])
    sub["exit_time"]    = sub[col_t].where(sub["has_bounce"], sub["settle_time"])
    sub["exit_price_c"] = sub[col_p].where(sub["has_bounce"],
                            sub["inferred_result"].map({"no": 100, "yes": 0})).astype(float)
    sub["exit_reason"]  = "bounce"
    sub.loc[~sub["has_bounce"] & (sub["inferred_result"] == "no"),  "exit_reason"] = "settled_no"
    sub.loc[~sub["has_bounce"] & (sub["inferred_result"] == "yes"), "exit_reason"] = "settled_yes"

    ep = sub["entry_no_price"].astype(float)
    xp = sub["exit_price_c"]
    n  = contracts

    gross    = (xp - ep) / 100.0 * n
    fee_in   = fee_rate * (ep / 100.0) * n
    fee_out  = fee_rate * (xp / 100.0) * n
    net      = gross - fee_in - fee_out

    sub["gross"]  = gross
    sub["net"]    = net
    sub["is_win"] = net > 0
    sub["hold_s"] = (
        pd.to_datetime(sub["exit_time"]) - pd.to_datetime(sub["entry_time"])
    ).dt.total_seconds().clip(lower=0)
    sub["is_train"] = pd.to_datetime(sub["entry_time"]) <= train_end_ts

    def _m(s):
        if s.empty:
            return _empty_metrics()
        nt  = len(s)
        win = s["is_win"].sum()
        curve = s.sort_values("exit_time")["net"].cumsum()
        mdd   = float((curve - curve.cummax()).min()) if len(curve) > 1 else 0.0
        return {
            "n":              nt,
            "hit_rate":       win / nt,
            "gross_pnl":      float(s["gross"].sum()),
            "net_pnl":        float(s["net"].sum()),
            "net_per_trade":  float(s["net"].mean()),
            "avg_win":        float(s.loc[s["is_win"],  "net"].mean()) if win > 0 else 0.0,
            "avg_loss":       float(s.loc[~s["is_win"], "net"].mean()) if (nt - win) > 0 else 0.0,
            "max_drawdown":   mdd,
            "avg_hold_h":     float(s["hold_s"].mean()) / 3600,
            "med_hold_h":     float(s["hold_s"].median()) / 3600,
        }

    return {
        "all":   _m(sub),
        "train": _m(sub[sub["is_train"]]),
        "test":  _m(sub[~sub["is_train"]]),
        "df":    sub,
    }


def _empty_metrics() -> dict:
    z = {k: 0 for k in [
        "n", "hit_rate", "gross_pnl", "net_pnl", "net_per_trade",
        "avg_win", "avg_loss", "max_drawdown", "avg_hold_h", "med_hold_h",
    ]}
    return z
