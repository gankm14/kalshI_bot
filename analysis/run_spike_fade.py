#!/usr/bin/env python3
"""
Spike-Fade strategy backtest via the standard framework.

Runs SpikeFadeStrategy through Backtester and writes the standard report + charts.
Validates that the framework Strategy reproduces the research-script numbers.

Usage:
    python analysis/run_spike_fade.py
    python analysis/run_spike_fade.py --spike 20 --revert 5 --slip 2
"""
from __future__ import annotations
import argparse, logging, sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from analysis.backtest.engine import Backtester
from analysis.backtest.strategies.spike_fade import SpikeFadeStrategy

DB_PATH     = ROOT / "data"  / "kalshi.duckdb"
REPORT_PATH = ROOT / "notes" / "spike_fade_backtest.md"
CHART_DIR   = ROOT / "analysis" / "charts" / "spike_fade"

START_DATE = date(2024, 1, 1)   # effective start = DB start (2026-03-18)
END_DATE   = date(2026, 6, 2)
TRAIN_END  = date(2026, 5, 10)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--spike", type=int, default=20)
    ap.add_argument("--revert", type=int, default=5)
    ap.add_argument("--lookback", type=int, default=10)
    ap.add_argument("--slip", type=float, default=2.0)
    ap.add_argument("--contracts", type=float, default=1.0)
    args = ap.parse_args()

    strat = SpikeFadeStrategy(
        lookback=args.lookback, spike_min=args.spike, revert_target=args.revert,
        slippage_c=args.slip, contracts_per_trade=args.contracts,
    )
    # fee_round_up=False => smooth per-contract fees (at-scale edge), matches research.
    bt = Backtester(str(DB_PATH), fee_round_up=False)
    result = bt.run(strat, START_DATE, END_DATE, train_end_date=TRAIN_END)

    text = result.render_markdown(REPORT_PATH)
    charts = result.render_charts(CHART_DIR)
    print(text)
    print("\nCharts:", *(str(c) for c in charts), sep="\n  ")
    print(f"\nReport -> {REPORT_PATH}")


if __name__ == "__main__":
    main()
