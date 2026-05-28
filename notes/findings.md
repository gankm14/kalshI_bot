# Findings Log

Append-only record of analysis results, data discoveries, and hypotheses.

---

## 2026-05-24 — 7-Day Backfill Sanity Check

**Dataset**: 25,666,245 trades, 2026-05-17 12:27 UTC → 2026-05-24 12:27 UTC

**Coverage**: All 84 two-hour windows completed cleanly. Every window's min/max timestamps matched its boundaries exactly. No cap hits (largest window: ~306K trades, cap ~454K).

**Volume**: ~3.7M trades/day average (higher than the initial ~2.5M estimate). NBA playoff days (SAS-OKC, CLE-NYK) drive the peak.

**Platform outage**: 2026-05-21 03:06–05:00 UTC — ~90-minute blackout, real Kalshi downtime, not a collection gap. Confirmed by zero platform-wide trades across all tickers.

**Integrity**: Zero duplicates, zero NULLs, all prices in [0,100], 99.98% of trades sum yes+no=100 (±1 rounding artifact).

**taker_side**: 66% yes / 34% no — persistent 2:1 skew, likely structural.

**Diurnal pattern**: Trough 04:00 UTC (midnight ET), peak 22:00 UTC (6pm ET, NBA tipoff). Clean US-primetime concentration.

**Top markets**: SAS-OKC and CLE-NYK NBA playoff games dominate both trade count and volume.

**Ticker distribution**: 1.25M unique tickers, 75% with exactly 1 trade — extreme long tail, normal for a prediction market.

---

## 2026-05-28 — 90-Day Backfill Sanity Check

**Dataset**: 176,683,476 trades, 2026-03-18 20:13 UTC → 2026-05-25 01:01 UTC

**Actual history depth**: ~67 days, not 90. The public endpoint's rolling window starts at ~March 18. Earlier windows returned zero trades. Authenticated `/historical/trades` required for older data.

**Runtime**: ~54.5 hours for the full 90-day request (67 days of real data). Final 7 days (May 18–25) matched the 7-day backfill exactly.

**Cursor cap**: One May 23 window returned 525,439 trades (526 pages) — above the ~454K cap previously measured. The cap is not perfectly fixed; peak event days can push higher. Watch this if `BUCKET_HOURS=2` becomes insufficient.

**Failed windows**: ~10 windows on March 30–31 and April 1 hit cursor timeouts mid-pagination (high-volume days, sessions ran too long). Those 14 hours of data are present but systematically undercounted. Exclude March 30–31 from hourly analysis.

**March 18–21 boundary data**: First 3 days show chaotic hourly swings (200K one hour, 3 the next). This is the API returning inconsistent data at the edge of its rolling history. Use April 1 onward for time-series work; daily totals from March 22 onward are usable.

**Platform outages (April–May)**: 20 complete 1-hour blackouts (60/60 zero-trade minutes). Several at 03:00–04:00 UTC (scheduled maintenance), several at 13:00–16:00 UTC (unscheduled). Real events, faithfully captured.

**Volume trend**: Daily trades grew from ~1.5–2.3M in late March to 3.7–4.0M in mid-May, driven by NBA playoff ramp-up. May 9 UFC fight (Chimaev vs. Strickland) was the single most traded market over the full 90 days (210K trades).

**taker_side**: 67.2% yes / 32.8% no across 90 days — confirms the 2:1 skew is structural, not a recent artifact.

**Reliable analysis window**: April 1 – May 25, 2026. ~55 days, ~160M trades.

**Next**: set up incremental schedule to keep data current.
