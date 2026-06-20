#!/bin/bash
# Wrapper to run the PAPER trader under caffeinate (prevents idle sleep on a laptop)
# and pin it to the project's Python + working directory. Used by the launchd agent
# (com.kalshi.papertrader) and runnable by hand.
#
# PAPER TRADING ONLY — this launches bot/paper_trader.py, which never places real orders.
#
# Override the DB for testing:  PAPER_DB=/tmp/test.duckdb bot/run_paper_trader.sh
set -euo pipefail

PROJECT_DIR="/Users/gannonkm/PycharmProjects/Kalshi_Bot"
PYTHON="/Users/gannonkm/miniconda3/bin/python"
DB="${PAPER_DB:-data/paper.duckdb}"

cd "$PROJECT_DIR"

# caffeinate flags: -i prevent idle sleep, -s prevent sleep on AC power.
# NOTE: closing the laptop lid still sleeps unless in clamshell mode with external
# power+display. Keep it plugged in and lid open for an uninterrupted 14-day run.
exec caffeinate -i -s \
    "$PYTHON" bot/paper_trader.py --db "$DB" run "$@"
