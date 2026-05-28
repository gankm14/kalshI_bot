#!/usr/bin/env bash
# daily_pull.sh — Run the full daily Kalshi ingestion pipeline.
# Steps: incremental trade pull → market metadata pull → freshness check
# Exits non-zero if any step fails or data is stale.

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

PYTHON="/Users/gannonkm/miniconda3/bin/python"
LOG="$PROJECT_DIR/data/daily_pull.log"
MAX_AGE_HOURS=2

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }

log "===== daily_pull START ====="

log "--- Step 1: incremental trade pull ---"
"$PYTHON" kalshi_trades.py incremental 2>&1 | tee -a "$LOG"

log "--- Step 2: market metadata pull ---"
"$PYTHON" scripts/pull_markets.py 2>&1 | tee -a "$LOG"

log "--- Step 3: freshness check (max age ${MAX_AGE_HOURS}h) ---"
"$PYTHON" kalshi_trades.py freshness --max-age-hours "$MAX_AGE_HOURS" 2>&1 | tee -a "$LOG"

log "===== daily_pull DONE ====="
