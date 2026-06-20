# Strategy: StalePriceMeanReversionStrategy

_Generated: 2026-05-30 13:23 UTC_
_Data window: 2024-01-01 → 2026-05-28 · train ≤ 2026-04-15 · test > 2026-04-15_
_Defaults — no parameter sweep_

## Hypothesis

A >5¢ yes_price move within 60s on <10 contracts of volume is more likely a thin-book accident than informed flow. Fade the move; exit at half-reversion, 30-min timeout, or settlement.

## Headline numbers

| Metric | In-sample | Out-of-sample | Overall |
| --- | ---: | ---: | ---: |
| Trades | 33,396 | 73,851 | 107,247 |
| Hit rate | 65.6% | 66.3% | 66.1% |
| Net P&L | $+686.80 | $+1,499.35 | $+2,186.15 |
| Net / trade | +2.06¢ | +2.03¢ | +2.04¢ |
| Gross / trade | — | +4.39¢ | — |
| Gross P&L | — | — | $+4,690.31 |
| Total fees | — | — | $+2,504.16 |

## Capacity

| Metric | Value |
| --- | ---: |
| Active days | 70 |
| Avg signals/day | 1532.1 |
| Total entry $ vol | $42,514.03 |
| Avg entry $/day | $607.34 |

At 1 contract per trade, capital requirement is trivial; capacity scales
linearly with order-book depth at each strike.

## Exit-reason distribution

| Exit reason | Count | % |
| --- | ---: | ---: |
| half_reversion | 68,590 | 64.0% |
| timeout_30m | 34,075 | 31.8% |
| settled | 4,582 | 4.3% |

## Top categories by trade count

| Category | Trades | Hit rate | Net P&L | Net/trade (¢) |
| --- | ---: | ---: | ---: | ---: |
| MLB | 15,707 | 64.3% | $+505.78 | +3.22¢ |
| Crypto – Other | 13,734 | 66.3% | $+74.26 | +0.54¢ |
| Tennis | 11,175 | 67.2% | $-14.23 | -0.13¢ |
| NBA | 10,149 | 67.9% | $+265.51 | +2.62¢ |
| Esports | 9,244 | 63.9% | $+40.22 | +0.44¢ |
| Other | 8,668 | 66.7% | $+410.18 | +4.73¢ |
| Weather | 7,946 | 60.7% | $+232.75 | +2.93¢ |
| Crypto – BTC | 6,614 | 70.2% | $-1.44 | -0.02¢ |
| Soccer | 5,200 | 65.2% | $+93.75 | +1.80¢ |
| Crypto – ETH | 3,020 | 71.2% | $+50.58 | +1.67¢ |

## Verdict

**needs refinement (positive but thin)**

Net edge (OOS) of **+2.03¢ / trade** over **73,851** trades, hit
rate **66.3%**. The signal exists but the per-trade edge is too thin to justify infra. Tighten filters or sub-sample categories.

## Caveats

- Settlement is inferred from final-trade price (≤2¢ → NO, ≥98¢ → YES) plus
  ≥1h inactivity. Some markets misclassified.
- Fee formula assumes Kalshi 7% × price × contracts (both legs) — unverified
  against actual statements.
- Entry uses last-trade prices; live execution would face order-book depth /
  slippage, especially for the cross-strike and stale-reversion triggers.
