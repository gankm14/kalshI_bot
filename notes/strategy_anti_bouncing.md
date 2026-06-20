# Strategy: AntiBouncingStrategy

_Generated: 2026-05-30 13:22 UTC_
_Data window: 2024-01-01 → 2026-05-28 · train ≤ 2026-04-15 · test > 2026-04-15_
_Defaults — no parameter sweep_

## Hypothesis

INVERSE of bouncing: buy YES at ≥99¢ (equivalent to shorting NO at ≤1¢). Exit when YES drops below 97¢ or at settlement. If bouncing works, this should LOSE — it's a sanity check, not a candidate.

## Headline numbers

| Metric | In-sample | Out-of-sample | Overall |
| --- | ---: | ---: | ---: |
| Trades | 7,720 | 19,609 | 27,329 |
| Hit rate | 62.7% | 64.3% | 63.9% |
| Net P&L | $-409.71 | $-1,040.39 | $-1,450.10 |
| Net / trade | -5.31¢ | -5.31¢ | -5.31¢ |
| Gross / trade | — | -5.01¢ | — |
| Gross P&L | — | — | $-1,369.99 |
| Total fees | — | — | $+80.11 |

## Capacity

| Metric | Value |
| --- | ---: |
| Active days | 70 |
| Avg signals/day | 390.4 |
| Total entry $ vol | $27,056.02 |
| Avg entry $/day | $386.51 |

At 1 contract per trade, capital requirement is trivial; capacity scales
linearly with order-book depth at each strike.

## Exit-reason distribution

| Exit reason | Count | % |
| --- | ---: | ---: |
| settled_yes | 17,465 | 63.9% |
| stop_loss | 9,864 | 36.1% |

## Top categories by trade count

| Category | Trades | Hit rate | Net P&L | Net/trade (¢) |
| --- | ---: | ---: | ---: | ---: |
| MLB | 7,467 | 82.4% | $-277.70 | -3.72¢ |
| Other | 4,778 | 63.7% | $-279.21 | -5.84¢ |
| NBA | 3,060 | 61.3% | $-171.31 | -5.60¢ |
| Weather | 2,038 | 47.1% | $-87.59 | -4.30¢ |
| Tennis | 1,268 | 18.8% | $-110.74 | -8.73¢ |
| Esports | 1,192 | 55.3% | $-69.79 | -5.85¢ |
| Politics | 1,150 | 73.9% | $-44.84 | -3.90¢ |
| College Sports | 880 | 66.8% | $-56.26 | -6.39¢ |
| FX / Macro | 880 | 49.2% | $-35.58 | -4.04¢ |
| Crypto – BTC | 815 | 76.7% | $-3.06 | -0.38¢ |

## Verdict

**kill (negative edge)**

Net edge (OOS) of **-5.31¢ / trade** over **19,609** trades, hit
rate **64.3%**. Even gross — i.e. ignoring fees — the strategy loses (-5.01¢/trade). Direction is wrong. Drop unless useful as an anti-signal.

## Caveats

- Settlement is inferred from final-trade price (≤2¢ → NO, ≥98¢ → YES) plus
  ≥1h inactivity. Some markets misclassified.
- Fee formula assumes Kalshi 7% × price × contracts (both legs) — unverified
  against actual statements.
- Entry uses last-trade prices; live execution would face order-book depth /
  slippage, especially for the cross-strike and stale-reversion triggers.
