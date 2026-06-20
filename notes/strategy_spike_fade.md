# Strategy Discovery: Spike-Fade (Overshoot Reversion)

_Research: 2026-06-07 · analysis/research/*.py · framework: analysis/backtest/strategies/spike_fade.py_

## TL;DR

A new, robust, **high-capacity** strategy discovered from first principles. Fade
large short-horizon price spikes in sentiment-driven markets; harvest the partial
reversion.

**Headline (1 contract, R=5¢ revert target, 2¢/side slippage, real fee model):**

| metric | value |
| --- | ---: |
| net edge / trade | **+6.3¢** |
| triggers (75 days) | **72,161** (~960/day) |
| win rate | 62.9% |
| revert exits (fast scalp) | 76.3% @ +13.5¢ avg |
| settle exits (the tail) | 23.7% @ −16.5¢ avg |
| median hold | **6 minutes** (p90 2.7h) |
| in-sample vs out-of-sample | +6.34¢ vs +6.34¢ (identical) |
| weeks positive | **12 / 12** |
| max drawdown (1 ct) | −$6.89 over 72k trades |
| PnL concentration | top 500 trades = 8.9% of net (diffuse) |
| survives removing top 1% winners | +5.6¢ |
| survives 3¢/side slippage (6¢ round-trip) | +4–5¢ |

This **beats Bouncing per-trade** (+6¢) and has **~100× the frequency**, with a
far cleaner risk profile (high win rate + diffuse PnL, not a few jackpots).

## How it was found (the research chain)

1. **Calibration map** (`calibration.py`, `calibration2.py`). Across the entire
   inferred-settlement universe, traded price ≈ realized YES frequency at every
   level (30¢→28.8%, 70¢→70.9%, 95¢→95.5%). **The market is efficient for
   directional hold-to-settlement bets** — no edge there. (A look-ahead artifact
   initially suggested a huge midrange YES edge; it vanished on a tradeable
   `close_time` clock. Lesson re-learned.)

2. **Reversion surface** (`reversion.py`). Edge lives in microstructure, not
   direction. Over 95M observations, E[forward move] is monotonically **negative
   after up-moves and positive after down-moves** across the whole price range —
   universal short-horizon reversion. Strongest at the extremes.

3. **Spread test** (`spread.py`). Is the reversion just the bid-ask bounce?
   Effective spread (price gap when aggressor side flips) is ~2–3¢. But measuring
   reversion on **same-side prints only** (ask-to-ask, bounce stripped) the
   overshoot **survives**: −4.15¢ after an up-spike near 90¢, +2.33¢ after a dip
   near 10¢. The overshoot is **real**, and largest where the spread is smallest.

4. **Segmented backtest** (`spike_fade_backtest.py`, `spike_fade_segments.py`).
   The edge is driven by three economically-motivated filters (each OOS-confirmed):
   - **Spike size**: ≥50¢→+14¢, 30–50→+6.6¢, 20–30→+3.4¢, **10–15→−0.6¢**
     (small "spikes" are bid-ask noise and lose). Require **≥20¢**.
   - **Category**: crypto **loses** (BTC −1.2, ETH −1.5) — those markets track a
     real external price, so a move is information, not overshoot. Sentiment markets
     (sports/weather/index) **win**. **Exclude crypto & tennis** (mechanism, not
     curve-fit).
   - **Price band**: revert best at extremes ([90,98)=+7¢, [0,10)=+4.6¢); the dead
     middle [40,60)=−1.1¢.

## Strategy specification

```
Universe : settled+inferred markets, 50..5000 trades, EXCLUDING crypto & tennis.
Trigger  : first per ticker —
           up-spike   : yes rose  ≥20¢ over last 10 trades AND price ∈ [75,97] → BUY NO
           down-spike : yes fell  ≥20¢ over last 10 trades AND price ∈ [ 3,25] → BUY YES
Exit     : revert by 5¢ toward the fade → sell into book (pay slippage)
           else hold to settlement (fee-free)   [optional time-stop, see below]
Costs    : per-side slippage (taker model) + real Kalshi fee 0.07·C·P·(1−P), settle free.
```

`SpikeFadeStrategy` in `analysis/backtest/strategies/spike_fade.py`; run with
`python analysis/run_spike_fade.py` (report → `notes/spike_fade_backtest.md`).

## Parameter sensitivity (net ¢/trade)

| revert R | slip 0 | slip 1 | slip 2 | slip 3 | revert% |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 3  | +5.0 | +4.1 | +3.1 | +2.2 | 80% |
| 5  | +8.0 | +7.2 | +6.3 | +4.6 | 76% |
| 8  | +10.4 | +8.7 | +6.9 | +5.2 | 72% |
| 12 | +10.9 | +9.2 | +7.5 | +5.8 | 67% |

Higher R = larger but rarer reverts. All positive, IS≈OOS throughout.

## Per-category robustness (R=5, slip=2¢/side, n≥300)

Every category positive OOS: NFL +15.6, Cricket +12.8, UFC +12.2, WNBA +9.0,
PGA +8.4, Politics +7.5, NHL +7.0, MLB +6.6, NBA +5.9, Soccer +5.5, Weather +5.5,
Esports +3.0, Index +1.3. Breadth across ~17 independent categories is the
strongest evidence the edge is real, not one series.

## Operational variant: time-stop (never hold to settlement)

| exit rule | net¢ | max loss | p90 hold |
| --- | ---: | ---: | ---: |
| hold to settlement | +6.34 | −entry | 2.7h |
| 30-min stop | +5.29 | −29¢ | 0.9h |
| 6-hour stop | +6.05 | −29¢ | 2.7h |

A 30-min stop gives up ~1¢ to **bound max loss and keep holds < 1h** — attractive
for fast, risk-controlled capital turnover.

## Caveats / open risks (read before risking capital)

1. **Fill size unverified.** The perennial question. These are more liquid markets
   than Bouncing's 1¢ micro-markets, but tape data has no depth. The 76% revert
   exits assume you can sell into the reverting print; the +13.5¢ avg revert implies
   exits often catch a *gap* down — fillability there is the main risk. **Validate
   live** (extend the paper trader; log book depth at entry/exit).
2. **Slippage model** is a 2–3¢/side taker assumption, validated against the measured
   2–3¢ full spread. Posting limit orders into the reverting flow could do *better*;
   thin books could do worse. Edge survives 3¢/side (6¢ round-trip) at +4–5¢.
3. **Settlement-inference universe** conditions on clean settlement (final ≤2/≥98,
   ≥1h idle). OOS≈IS argues against material truncation bias, but it's not zero.
4. **One trade per ticker** in the backtest (first spike). Live could take more
   (more capacity) but introduces intra-market correlation.

## ⚠️ Data-quality bug found during this work

`trades.created_ts` is a **constant +14400s (exactly 4h)** ahead of
`epoch(created_time)` — a timezone bug in ingest (`kalshi_trades.py` `_to_row`).
**Never compare/mix the two columns.** Use `created_time` as the source of truth
(the framework does). An early version of this research mixed them and mis-classified
~75% of reverts as settlements; fixed by aligning clocks. Worth fixing at the source
before the server migration.

## Next steps

1. Extend `bot/paper_trader.py` with a SpikeFade mode + order-book depth logging to
   answer the fill-size question live.
2. Decide operating point (R=5 hold-to-settle for max edge, or R=5 + 30-min stop for
   bounded risk).
3. Compare/co-deploy with Bouncing (different regimes; low correlation likely).
