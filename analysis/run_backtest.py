#!/usr/bin/env python3
"""
Run the BuyAndHoldNoStrategy backtest and produce a report + charts.

Usage:
    python analysis/run_backtest.py
    python analysis/run_backtest.py --threshold 90 --contracts 50
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from analysis.backtest import Backtester
from analysis.backtest.strategies import BuyAndHoldNoStrategy

REPORT_PATH = ROOT / "notes" / "backtest_buy_no_95.md"
CHART_DIR   = ROOT / "analysis" / "charts" / "backtest_buy_no_95"
DB_PATH     = ROOT / "data" / "kalshi.duckdb"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold",  type=int,   default=95,
                    help="yes_price_cents trigger (default 95)")
    ap.add_argument("--contracts",  type=float, default=100.0,
                    help="Contracts per trade (default 100)")
    ap.add_argument("--start",      default="2026-03-18",
                    help="Backtest start date YYYY-MM-DD")
    ap.add_argument("--end",        default="2026-05-28",
                    help="Backtest end date YYYY-MM-DD")
    ap.add_argument("--train-end",  default="2026-04-28",
                    help="Train/test split date (default 2026-04-28)")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    strategy = BuyAndHoldNoStrategy(
        threshold_cents=args.threshold,
        contracts_per_trade=args.contracts,
    )
    bt = Backtester(str(DB_PATH))
    result = bt.run(
        strategy,
        start_date=date.fromisoformat(args.start),
        end_date=date.fromisoformat(args.end),
        train_end_date=date.fromisoformat(args.train_end),
    )

    # ── Print summary to stdout ────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"  BuyAndHoldNoStrategy (yes≥{args.threshold}¢, {int(args.contracts)} contracts)")
    print(f"{'='*60}")
    print(f"  Signals generated:  {result.n_signals}")
    print(f"  Unsettled/skipped:  {result.n_unsettled}")
    print(f"  Completed trades:   {result.total_trades}")
    if result.total_trades > 0:
        print(f"  Hit rate:           {100*result.hit_rate:.1f}%")
        print(f"  Gross P&L:          ${result.gross_pnl:+,.2f}")
        print(f"  Total fees:         ${result.total_fees:+,.2f}")
        print(f"  Net P&L:            ${result.net_pnl:+,.2f}")
        print(f"  Max drawdown:       ${result.max_drawdown:+,.2f}")
    print(f"{'='*60}\n")

    # ── Full trade list ────────────────────────────────────────────────────────
    if result.total_trades > 0:
        print(f"{'Ticker':<50} {'Entry¢':>6} {'Exit¢':>5} {'Result':>6} "
              f"{'Net $':>8} {'Hold':>8}")
        print("-" * 90)
        for t in sorted(result.trades, key=lambda x: x.position.entry_time):
            hold_h = t.holding_seconds / 3600
            hold_str = f"{hold_h:.1f}h" if hold_h < 24 else f"{hold_h/24:.1f}d"
            print(
                f"{t.position.ticker[:50]:<50} "
                f"{t.position.entry_price_cents:>6} "
                f"{t.exit.exit_price_cents:>5} "
                f"{'WIN' if t.is_winner else 'LOSS':>6} "
                f"{t.net_pnl_dollars:>+8.2f} "
                f"{hold_str:>8}"
            )

    # ── Write report + charts ─────────────────────────────────────────────────
    md = result.render_markdown(path=REPORT_PATH)
    charts = result.render_charts(CHART_DIR)

    print(f"\nReport → {REPORT_PATH}")
    for c in charts:
        print(f"Chart  → {c}")


if __name__ == "__main__":
    main()
