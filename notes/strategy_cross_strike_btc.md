# Strategy: CrossStrikeBTCStrategy

_Generated: 2026-05-30 13:22 UTC_
_Data window: 2024-01-01 → 2026-05-28 · train ≤ 2026-04-15 · test > 2026-04-15_
_Defaults — no parameter sweep_

## Hypothesis

For KXBTC hourly strike markets in the same expiry window, P(BTC > strike) must monotonically decrease with strike. When that ordering is violated (lower strike priced CHEAPER than a higher strike), buy the underpriced strike and hold to settlement.

## Headline numbers

| Metric | In-sample | Out-of-sample | Overall |
| --- | ---: | ---: | ---: |
| Trades | 4,680 | 6,109 | 10,789 |
| Hit rate | 5.1% | 7.9% | 6.7% |
| Net P&L | $-56.79 | $+20.09 | $-36.70 |
| Net / trade | -1.21¢ | +0.33¢ | -0.34¢ |
| Gross / trade | — | +0.75¢ | — |
| Gross P&L | — | — | $+5.78 |
| Total fees | — | — | $+42.48 |

## Capacity

| Metric | Value |
| --- | ---: |
| Active days | 70 |
| Avg signals/day | 154.1 |
| Total entry $ vol | $713.22 |
| Avg entry $/day | $10.19 |

At 1 contract per trade, capital requirement is trivial; capacity scales
linearly with order-book depth at each strike.

## Exit-reason distribution

| Exit reason | Count | % |
| --- | ---: | ---: |
| settled_no | 10,070 | 93.3% |
| settled_yes | 719 | 6.7% |

## Top categories by trade count

| Category | Trades | Hit rate | Net P&L | Net/trade (¢) |
| --- | ---: | ---: | ---: | ---: |
| Crypto – BTC | 10,789 | 6.7% | $-36.70 | -0.34¢ |

## Verdict

**needs refinement (marginal edge)**

Net edge (OOS) of **+0.33¢ / trade** over **6,109** trades, hit
rate **7.9%**. The signal exists but the per-trade edge is too thin to justify infra. Tighten filters or sub-sample categories.

## Caveats

- Settlement is inferred from final-trade price (≤2¢ → NO, ≥98¢ → YES) plus
  ≥1h inactivity. Some markets misclassified.
- Fee formula assumes Kalshi 7% × price × contracts (both legs) — unverified
  against actual statements.
- Entry uses last-trade prices; live execution would face order-book depth /
  slippage, especially for the cross-strike and stale-reversion triggers.
