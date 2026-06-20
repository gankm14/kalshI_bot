"""Backtester: wires Strategy → data → CompletedTrade → BacktestResult."""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

import pandas as pd
import duckdb

from .fees import is_settlement_reason, round_trip_fees
from .result import BacktestResult
from .signals import CompletedTrade, Exit, Position, Signal
from .strategy import Strategy

log = logging.getLogger("backtest.engine")

# ── Category classifier ────────────────────────────────────────────────────────
# Rules are checked in order; first match wins.
# KXMVENBASING (NBA) must appear before KXMVE (Esports).
_CATEGORY_RULES: list[tuple[str, list[str]]] = [
    # Crypto
    ("Crypto – BTC",      ["KXBTC"]),
    ("Crypto – ETH",      ["KXETH"]),
    ("Crypto – SOL",      ["KXSOL"]),
    ("Crypto – Other",    ["KXXRP", "KXDOGE", "KXBNB", "KXAVAX", "KXLINK", "KXHYPE",
                           "KXADA", "KXOP", "KXDOT"]),
    # Basketball — KXMVENBASING before KXMVE (Esports)
    ("NBA",               ["KXNBA", "KXMVENBASING"]),
    ("WNBA",              ["KXWNBA"]),
    ("Basketball – Intl", ["KXEUROLEAGUE", "KXCBA", "KXJBLEAGUE", "KXKBL", "KXACB"]),
    # Baseball
    ("MLB",               ["KXMLB"]),
    ("Baseball – Intl",   ["KXNPB", "KXKBO"]),
    # Other N. American team sports
    ("NHL",               ["KXNHL"]),
    ("NFL",               ["KXNFL"]),
    ("College Sports",    ["KXNCAA", "KXCFB", "KXCBB", "KXMARMAD"]),
    # Combat / Racing
    ("UFC/MMA",           ["KXUFC", "KXMMA"]),
    ("Boxing",            ["KXBOXING"]),
    ("NASCAR",            ["KXNASCAR"]),
    # Racket sports
    ("Tennis",            ["KXATP", "KXWTA", "KXITF"]),
    # Esports — KXMVE* after KXMVENBASING check above
    ("Esports",           ["KXMVE", "KXCS2", "KXLOL", "KXCOD", "KXFIFA", "KXVALORANT"]),
    # Cricket
    ("Cricket",           ["KXIPL", "KXBBL", "KXT20", "KXPSL"]),
    # Soccer — all leagues
    ("Soccer",            ["KXMLS", "KXLALIGA", "KXEPL", "KXLIGAMX", "KXUCL", "KXUEL",
                           "KXSERIEA", "KXBUNDESLIGA", "KXLIGUE1", "KXCONMEBOL",
                           "KXJLEAGUE", "KXALEAGUE", "KXKLEAGUE", "KXINTLFRIENDLY",
                           "KXLIGAPORTUGAL", "KXSUPERLIG", "KXARGPREMDIV", "KXBRASILEIR",
                           "KXSAUDIPL", "KXEGYPL", "KXDIMAY", "KXCHNSL", "KXURYPDG",
                           "KXECULPG", "KXAPFDDH", "KXUEFACL", "KXUEFAEL", "KXCONCA",
                           "KXEFLCHAMPIO", "KXNWSL", "KXFACUP", "KXUSL", "KXPERLIGA1",
                           "KXUFL"]),
    # Golf
    ("PGA / Golf",        ["KXPGA"]),
    # Financial markets
    ("FX / Macro",        ["KXEURUSD", "KXUSDJPY", "KXGBP", "KXFED", "KXCPI",
                           "KXWTI", "KXNATGAS", "KXGOLD", "KXSILVER", "KXBRENT",
                           "KXOIL"]),
    ("Index",             ["NASDAQ100I", "INXI", "KXSPX", "KXNASDAQ", "KXNDX", "KXINXU"]),
    # Politics
    ("Politics",          ["KXPRES", "KXSENATE", "KXELEC", "KXTRUMP", "KXUNMENTION",
                           "KXEXORDERS", "KXVANCE", "KXSECPRESS", "KXHORMUZNORM",
                           "KXBERNIEMENTION", "KXPOLITICSMENTION"]),
    # Weather — KXHIGH/KXLOW cover city-specific series (KXHIGHLAX, KXHIGHTSEA, etc.)
    ("Weather",           ["KXTEMP", "KXHURR", "KXHIGH", "KXLOW", "KXTOPSERIES",
                           "KXPRECIP"]),
    # Entertainment
    ("Entertainment",     ["KXSPOTIFY", "KXOSCARS", "KXGRAMMY", "KXFEATURE"]),
]

def _categorize(series_ticker: str) -> str:
    s = (series_ticker or "").upper()
    for cat, prefixes in _CATEGORY_RULES:
        if any(s.startswith(p) for p in prefixes):
            return cat
    return "Other"


class Backtester:
    """
    Runs a Strategy over a date range against the DuckDB trades + markets data.

    Usage::

        bt = Backtester("data/kalshi.duckdb")
        result = bt.run(
            strategy,
            start_date=date(2026, 3, 18),
            end_date=date(2026, 5, 28),
            train_end_date=date(2026, 4, 28),
        )
    """

    def __init__(self, db_path: str, fee_round_up: bool = False):
        self.db_path = db_path
        self.con = duckdb.connect(db_path, read_only=True)
        # fee_round_up=False → smooth per-contract fees (at-scale edge).
        # fee_round_up=True  → real per-order ceil-to-cent (penalizes tiny orders).
        self.fee_round_up = fee_round_up

    def run(
        self,
        strategy: Strategy,
        start_date: date,
        end_date: date,
        train_end_date: Optional[date] = None,
    ) -> BacktestResult:
        strategy.con = self.con
        strategy.start_date = start_date
        strategy.end_date = end_date

        log.info("Loading trades (%s → %s) …", start_date, end_date)
        trades_df = self._load_trades(strategy, start_date, end_date)
        log.info("  %d trades loaded.", len(trades_df))

        log.info("Computing entry signals …")
        signals: list[Signal] = strategy.entry_signals(trades_df)
        n_signals = len(signals)
        log.info("  %d entry signals.", n_signals)

        if not signals:
            return BacktestResult(
                [], strategy.__class__.__name__,
                train_end_date, start_date, end_date,
                n_signals=0, n_unsettled=0,
            )

        log.info("Loading settlement data …")
        settlements = self._load_settlements([s.ticker for s in signals])
        log.info("  %d settlements found.", len(settlements))

        log.info("Simulating positions …")
        completed: list[CompletedTrade] = []
        n_unsettled = 0

        for sig in signals:
            position = Position(
                position_id=f"{sig.ticker}_{sig.signal_time.timestamp():.0f}",
                ticker=sig.ticker,
                direction=sig.direction,
                entry_time=sig.signal_time,
                entry_price_cents=sig.signal_price_cents,
                contracts=sig.contracts,
                category=_categorize(
                    settlements.get(sig.ticker, {}).get("series_ticker")
                    or sig.metadata.get("series_ticker", "")
                ),
                metadata=sig.metadata,
            )

            settlement = settlements.get(sig.ticker)

            # Per-ticker trades (only loaded if strategy needs them)
            if strategy.needs_ticker_trades and not trades_df.empty:
                ticker_trades = trades_df[
                    (trades_df["ticker"] == sig.ticker) &
                    (trades_df["created_time"] >= sig.signal_time)
                ].copy()
            else:
                ticker_trades = pd.DataFrame()

            exit_ev: Optional[Exit] = strategy.exit_signal(
                position, ticker_trades, settlement
            )

            if exit_ev is None:
                n_unsettled += 1
                continue

            trade = self._compute_trade(position, exit_ev, train_end_date)
            completed.append(trade)

        log.info(
            "Done: %d completed trades, %d unsettled/skipped.",
            len(completed), n_unsettled,
        )

        return BacktestResult(
            completed,
            strategy.__class__.__name__,
            train_end_date,
            start_date,
            end_date,
            n_signals=n_signals,
            n_unsettled=n_unsettled,
        )

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _load_trades(
        self, strategy: Strategy, start_date: date, end_date: date
    ) -> pd.DataFrame:
        universe = strategy.universe_sql()
        sql = f"""
            SELECT ticker, yes_price_cents, no_price_cents, count,
                   created_time, created_ts
            FROM trades
            WHERE ({universe})
              AND created_time >= ?::TIMESTAMP
              AND created_time <  (?::DATE + INTERVAL 1 DAY)::TIMESTAMP
            ORDER BY created_time
        """
        return self.con.execute(sql, [start_date.isoformat(), end_date.isoformat()]).df()

    def _load_settlements(self, tickers: list[str]) -> dict[str, dict]:
        if not tickers:
            return {}
        # Register ticker list as a virtual table (avoids giant IN clause)
        ticker_df = pd.DataFrame({"ticker": list(set(tickers))})
        self.con.register("_bt_tickers", ticker_df)
        rows = self.con.execute("""
            SELECT
                m.ticker,
                m.series_ticker,
                m.result,
                COALESCE(m.settled_time, m.close_time) AS settlement_time
            FROM markets m
            INNER JOIN _bt_tickers bt ON m.ticker = bt.ticker
            WHERE m.result IN ('yes', 'no', 'scalar')
        """).fetchall()
        return {
            row[0]: {
                "series_ticker":  row[1],
                "result":         row[2],
                "time":           row[3],
            }
            for row in rows
        }

    def _compute_trade(
        self,
        position: Position,
        exit_ev: Exit,
        train_end_date: Optional[date],
    ) -> CompletedTrade:
        ep = position.entry_price_cents
        xp = exit_ev.exit_price_cents
        c  = position.contracts

        gross = (xp - ep) / 100.0 * c
        fees  = round_trip_fees(
            ep, xp, c,
            exit_is_settlement=is_settlement_reason(exit_ev.reason),
            round_up=self.fee_round_up,
        )
        net   = gross - fees

        hold_s = max(0, int((exit_ev.exit_time - position.entry_time).total_seconds()))
        is_train = (
            train_end_date is None
            or position.entry_time.date() <= train_end_date
        )

        return CompletedTrade(
            position=position,
            exit=exit_ev,
            gross_pnl_dollars=gross,
            fees_dollars=fees,
            net_pnl_dollars=net,
            holding_seconds=hold_s,
            is_winner=net > 0,
            is_train=is_train,
        )
