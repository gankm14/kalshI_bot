# Strategy: PreSettlementConvergenceStrategy

_Generated: 2026-05-30 13:22 UTC_
_Data window: 2024-01-01 → 2026-05-28 · train ≤ 2026-04-15 · test > 2026-04-15_
_Defaults — no parameter sweep_

## Hypothesis

In the final 15 minutes of a market's life, extreme YES prices (90–99¢) and extreme NO prices (1–10¢) don't quite converge. Buy in that band; hold to settlement.

## Headline numbers

| Metric | In-sample | Out-of-sample | Overall |
| --- | ---: | ---: | ---: |
| Trades | 491,396 | 1,295,532 | 1,786,928 |
| Hit rate | 99.3% | 99.5% | 99.5% |
| Net P&L | $+6,211.99 | $+17,093.66 | $+23,305.65 |
| Net / trade | +1.26¢ | +1.32¢ | +1.30¢ |
| Gross / trade | — | +1.45¢ | — |
| Gross P&L | — | — | $+25,666.69 |
| Total fees | — | — | $+2,361.04 |

## Capacity

| Metric | Value |
| --- | ---: |
| Active days | 70 |
| Avg signals/day | 25527.5 |
| Total entry $ vol | $1,751,850.31 |
| Avg entry $/day | $25026.43 |

At 1 contract per trade, capital requirement is trivial; capacity scales
linearly with order-book depth at each strike.

## Exit-reason distribution

| Exit reason | Count | % |
| --- | ---: | ---: |
| settled_no | 1,542,707 | 86.3% |
| settled_yes | 244,221 | 13.7% |

## Top categories by trade count

| Category | Trades | Hit rate | Net P&L | Net/trade (¢) |
| --- | ---: | ---: | ---: | ---: |
| Esports | 1,342,911 | 100.0% | $+18,537.57 | +1.38¢ |
| MLB | 109,354 | 98.8% | $+1,517.10 | +1.39¢ |
| Crypto – BTC | 64,581 | 97.9% | $+692.66 | +1.07¢ |
| Crypto – Other | 39,437 | 94.4% | $-204.92 | -0.52¢ |
| Other | 30,891 | 99.0% | $+328.98 | +1.06¢ |
| NBA | 29,151 | 97.9% | $+320.49 | +1.10¢ |
| Tennis | 27,889 | 98.4% | $+915.23 | +3.28¢ |
| Crypto – ETH | 24,672 | 97.4% | $+243.72 | +0.99¢ |
| Weather | 23,118 | 99.4% | $+142.85 | +0.62¢ |
| Index | 19,635 | 99.4% | $+186.74 | +0.95¢ |

## Verdict

**needs refinement (positive but thin)**

Net edge (OOS) of **+1.32¢ / trade** over **1,295,532** trades, hit
rate **99.5%**. The signal exists but the per-trade edge is too thin to justify infra. Tighten filters or sub-sample categories.

## Caveats

- Settlement is inferred from final-trade price (≤2¢ → NO, ≥98¢ → YES) plus
  ≥1h inactivity. Some markets misclassified.
- Fee formula assumes Kalshi 7% × price × contracts (both legs) — unverified
  against actual statements.
- Entry uses last-trade prices; live execution would face order-book depth /
  slippage, especially for the cross-strike and stale-reversion triggers.
