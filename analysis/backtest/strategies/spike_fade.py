"""
SpikeFadeStrategy — fade large short-horizon overshoots; harvest the reversion.

Discovered via analysis/research/* (calibration -> reversion surface -> spread
test -> segmented backtest). The market is well-calibrated for hold-to-settlement
bets (no directional edge), but it OVERSHOOTS on aggressive moves and partially
reverts. Small moves (<15c over 10 trades) are just bid-ask noise; LARGE moves
(>=20c) into price extremes revert reliably — strongest in sentiment-driven
markets (sports/weather), absent in externally-anchored ones (crypto/tennis).

Entry (one per ticker, first qualifying spike):
  up-spike   : yes rose >= spike_min over `lookback` trades AND price in [hi_lo,hi_hi]
               -> BUY NO  (fade the move down)
  down-spike : yes fell >= spike_min over `lookback` trades AND price in [lo_lo,lo_hi]
               -> BUY YES (fade the move up)

Exit (whichever first):
  revert     : price reverts by `revert_target` toward the fade -> sell into book
  settlement : inferred from price convergence (NO->100/0, YES->100/0), fee-free

Universe : settled+inferred markets, 50..5000 trades, excluding crypto & tennis.
Costs    : per-side `slippage_c` baked into entry/exit leg prices (taker model);
           real Kalshi fee model (settlement leg free).

Validated (slip=2c/side, R=5): +5.2c/trade over ~72k trades, IS~=OOS, 12/12 weeks
positive, PnL diffuse (top 1% of winners removable, still +4.4c). See
notes/strategy_spike_fade.md.
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from analysis.backtest.signals import Exit, Position, Signal
from analysis.backtest.strategy import Strategy

log = logging.getLogger("backtest.spike_fade")

# External-price-anchored / efficient series that do NOT overshoot (excluded).
_EXCLUDE = ("KXBTC", "KXETH", "KXSOL", "KXXRP", "KXDOGE", "KXBNB", "KXAVAX",
            "KXLINK", "KXHYPE", "KXADA", "KXOP", "KXDOT", "KXATP", "KXWTA", "KXITF")


def _precompute_sql(lookback, spike_min, hi_lo, hi_hi, lo_lo, lo_hi,
                    revert_target, min_trades, max_trades) -> str:
    excl = " AND ".join(f"ts.series NOT LIKE '{p}%'" for p in _EXCLUDE)
    R = revert_target
    return f"""
    WITH uni AS (
        SELECT ticker, series, inferred_result, last_time
        FROM read_parquet('data/ticker_summary.parquet') ts
        WHERE settled AND inferred_result IS NOT NULL
          AND n_trades BETWEEN {min_trades} AND {max_trades}
          AND {excl}
    ),
    mv AS (
        SELECT t.ticker, t.created_ts, t.created_time, t.yes_price_cents AS p,
               lag(t.yes_price_cents, {lookback}) OVER w AS p_prev
        FROM trades t JOIN uni u ON t.ticker = u.ticker
        WHERE t.created_time >= ?::TIMESTAMP
          AND t.created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
        WINDOW w AS (PARTITION BY t.ticker ORDER BY t.created_ts)
    ),
    flagged AS (
        SELECT ticker, created_ts, created_time, p, p_prev,
               CASE WHEN p - p_prev >=  {spike_min} AND p BETWEEN {hi_lo} AND {hi_hi} THEN 'up'
                    WHEN p - p_prev <= -{spike_min} AND p BETWEEN {lo_lo} AND {lo_hi} THEN 'down' END AS dir
        FROM mv WHERE p_prev IS NOT NULL
    ),
    trig AS (
        SELECT * FROM flagged WHERE dir IS NOT NULL
        QUALIFY row_number() OVER (PARTITION BY ticker ORDER BY created_ts) = 1
    )
    SELECT
        g.ticker, u.series, g.dir,
        g.created_time AS entry_time, g.p AS entry_yes,
        u.inferred_result, u.last_time AS settle_time,
        min(t.created_time) FILTER (
            WHERE (g.dir='up'   AND t.yes_price_cents <= g.p - {R}) OR
                  (g.dir='down' AND t.yes_price_cents >= g.p + {R})) AS revert_time,
        arg_min(t.yes_price_cents, t.created_ts) FILTER (
            WHERE (g.dir='up'   AND t.yes_price_cents <= g.p - {R}) OR
                  (g.dir='down' AND t.yes_price_cents >= g.p + {R})) AS revert_yes
    FROM trig g
    JOIN uni u ON g.ticker = u.ticker
    LEFT JOIN trades t
      ON t.ticker = g.ticker AND t.created_ts > g.created_ts
         AND t.created_time <= u.last_time
    GROUP BY g.ticker, u.series, g.dir, g.created_time, g.p,
             u.inferred_result, u.last_time
    ORDER BY g.created_time
    """


class SpikeFadeStrategy(Strategy):
    needs_ticker_trades: bool = False

    def __init__(
        self,
        lookback: int = 10,
        spike_min: int = 20,
        revert_target: int = 5,
        hi_lo: int = 75, hi_hi: int = 97,
        lo_lo: int = 3,  lo_hi: int = 25,
        slippage_c: float = 2.0,
        min_trades: int = 50, max_trades: int = 5000,
        contracts_per_trade: float = 1.0,
    ):
        self.lookback = lookback
        self.spike_min = spike_min
        self.revert_target = revert_target
        self.hi_lo, self.hi_hi = hi_lo, hi_hi
        self.lo_lo, self.lo_hi = lo_lo, lo_hi
        self.slip = slippage_c
        self.min_trades, self.max_trades = min_trades, max_trades
        self.contracts = contracts_per_trade

    def universe_sql(self) -> str:
        return "FALSE"  # precompute does everything

    def entry_signals(self, trades_df: pd.DataFrame) -> list[Signal]:
        assert self.con is not None and self.start_date and self.end_date
        sql = _precompute_sql(self.lookback, self.spike_min, self.hi_lo, self.hi_hi,
                              self.lo_lo, self.lo_hi, self.revert_target,
                              self.min_trades, self.max_trades)
        sd, ed = self.start_date.isoformat(), self.end_date.isoformat()
        df = self.con.execute(sql, [sd, ed]).df()
        log.info("SpikeFade: %d triggers precomputed.", len(df))

        df["settle_ts"] = df["settle_time"].astype("datetime64[s]").astype("int64")
        df["rev_ts"] = pd.to_datetime(df["revert_time"]).astype("datetime64[s]").astype("int64")
        s = self.slip
        signals: list[Signal] = []
        for _, r in df.iterrows():
            up = r["dir"] == "up"
            ey = int(r["entry_yes"])
            entry_leg = (100 - ey) + s if up else ey + s          # leg we BUY (+slip)
            has_rev = pd.notna(r["revert_time"]) and r["rev_ts"] <= r["settle_ts"]
            if has_rev:
                xy = int(r["revert_yes"])
                exit_leg = ((100 - xy) if up else xy) - s         # sell into book (-slip)
                exit_time = r["revert_time"]; reason = "revert"
            else:
                res = r["inferred_result"]
                if up:   exit_leg = 100.0 if res == "no"  else 0.0
                else:    exit_leg = 100.0 if res == "yes" else 0.0
                exit_time = r["settle_time"]
                reason = "settled_no" if exit_leg == 100.0 else "settled_yes"
            signals.append(Signal(
                ticker=str(r["ticker"]),
                direction="no" if up else "yes",
                signal_time=r["entry_time"],
                signal_price_cents=int(round(entry_leg)),
                contracts=self.contracts,
                metadata={
                    "series_ticker": str(r["series"]),
                    "exit_time": exit_time,
                    "exit_price": int(round(exit_leg)),
                    "exit_reason": reason,
                    "spike_dir": r["dir"],
                    "entry_yes": ey,
                },
            ))
        return signals

    def exit_signal(self, position: Position, ticker_trades: pd.DataFrame,
                    settlement: Optional[dict]) -> Optional[Exit]:
        m = position.metadata
        if m.get("exit_price") is None or m.get("exit_time") is None:
            return None
        return Exit(exit_time=m["exit_time"],
                    exit_price_cents=int(m["exit_price"]),
                    reason=m.get("exit_reason", "unknown"))
