# Strategy: OvernightFadeStrategy

_Generated: 2026-05-30 13:23 UTC_
_Data window: 2024-01-01 → 2026-05-28 · train ≤ 2026-04-15 · test > 2026-04-15_
_Defaults — no parameter sweep_

## Hypothesis

Markets that move >10¢ during low-liquidity US overnight hours (00:00–06:00 UTC) overshoot. Fade the move during US trading hours (entry at first trade between 13:00–17:00 UTC). Exit at half-reversion, 21:00 UTC end-of-window, or settlement.

## Headline numbers

| Metric | In-sample | Out-of-sample | Overall |
| --- | ---: | ---: | ---: |
| Trades | 2,370 | 4,463 | 6,833 |
| Hit rate | 34.6% | 30.6% | 32.0% |
| Net P&L | $+8.48 | $-10.31 | $-1.83 |
| Net / trade | +0.36¢ | -0.23¢ | -0.03¢ |
| Gross / trade | — | +1.43¢ | — |
| Gross P&L | — | — | $+115.67 |
| Total fees | — | — | $+117.50 |

## Capacity

| Metric | Value |
| --- | ---: |
| Active days | 67 |
| Avg signals/day | 102.0 |
| Total entry $ vol | $2,644.49 |
| Avg entry $/day | $39.47 |

At 1 contract per trade, capital requirement is trivial; capacity scales
linearly with order-book depth at each strike.

## Exit-reason distribution

| Exit reason | Count | % |
| --- | ---: | ---: |
| half_reversion | 3,555 | 52.0% |
| eod_21utc | 2,792 | 40.9% |
| settled | 486 | 7.1% |

## Top categories by trade count

| Category | Trades | Hit rate | Net P&L | Net/trade (¢) |
| --- | ---: | ---: | ---: | ---: |
| Weather | 2,054 | 25.9% | $+6.71 | +0.33¢ |
| Other | 1,234 | 36.1% | $+4.75 | +0.39¢ |
| FX / Macro | 672 | 29.5% | $-6.24 | -0.93¢ |
| NBA | 485 | 34.8% | $+4.02 | +0.83¢ |
| Politics | 396 | 40.2% | $-1.64 | -0.41¢ |
| MLB | 380 | 45.0% | $+5.02 | +1.32¢ |
| Crypto – BTC | 355 | 23.7% | $-9.47 | -2.67¢ |
| Esports | 172 | 29.1% | $-2.72 | -1.58¢ |
| Tennis | 159 | 44.7% | $-0.66 | -0.42¢ |
| College Sports | 122 | 30.3% | $+0.54 | +0.44¢ |

## Verdict

**needs refinement (gross-positive, fees eat it)**

Net edge (OOS) of **-0.23¢ / trade** over **4,463** trades, hit
rate **30.6%**. Gross +1.43¢/trade survives but the assumed Kalshi fee (7% × price × contracts) absorbs the entire edge. Re-test under the verified fee schedule (potentially per-contract or vol-weighted) and consider tighter filters that avoid mid-band entries where fees bite hardest.

## Caveats

- Settlement is inferred from final-trade price (≤2¢ → NO, ≥98¢ → YES) plus
  ≥1h inactivity. Some markets misclassified.
- Fee formula assumes Kalshi 7% × price × contracts (both legs) — unverified
  against actual statements.
- Entry uses last-trade prices; live execution would face order-book depth /
  slippage, especially for the cross-strike and stale-reversion triggers.
