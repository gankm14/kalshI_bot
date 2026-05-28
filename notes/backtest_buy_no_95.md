# Backtest Report: BuyAndHoldNoStrategy

_Generated: 2026-05-28 23:10 UTC_  
_Data window: 2026-03-18 → 2026-05-28_  
_Train/test split: train ≤ 2026-04-28 | test > 2026-04-28_

## ⚠️  Data Coverage Note

The markets metadata table covers ~50,552 recently settled markets pulled on 2026-05-28. Only **57** of those had a trade in the trades DB where yes_price ≥ 95¢; **0** signals were excluded because settlement data was missing. This is a small sample — run `scripts/pull_markets.py --settled-pages 500` to backfill more historical settled market metadata and expand the universe.

## Summary

| Metric | In-Sample | Out-of-Sample | Overall |
| --- | ---: | ---: | ---: |
| Completed trades | 0 | 57 | 57 |
| Hit rate | 0.0% | 3.5% | 3.5% |
| Gross P&L | $+0.00 | $+84.00 | $+84.00 |
| Total fees | $+0.00 | $+22.12 | $+22.12 |
| Net P&L | $+0.00 | $+61.88 | $+61.88 |
| Avg win (net) | $+0.00 | $+89.79 | $+89.79 |
| Avg loss (net) | $+0.00 | $-2.14 | $-2.14 |
| Max drawdown | $+0.00 | $-89.88 | $-89.88 |
| Avg hold time | 0.0h | 31.0h | 31.0h |
| Median hold time | 0.0h | 0.2h | 0.2h |

## P&L by Market Category

| Category | Trades | Hit rate | Net P&L | Avg net/trade |
| --- | ---: | ---: | ---: | ---: |
| Other | 14 | 7.1% | $+59.83 | $+4.27 |
| Esports | 25 | 4.0% | $+30.94 | $+1.24 |
| FX / Macro | 5 | 0.0% | $-7.49 | $-1.50 |
| Weather | 13 | 0.0% | $-21.40 | $-1.65 |

## Holding Time Distribution

| Bucket | Count | % of trades |
| --- | ---: | ---: |
| <15min | 35 | 61.4% |
| 15–30min | 13 | 22.8% |
| 30min–1h | 4 | 7.0% |
| 1–2h | 2 | 3.5% |
| 2–4h | 0 | 0.0% |
| 4–8h | 0 | 0.0% |
| 8–24h | 0 | 0.0% |
| 1–3d | 0 | 0.0% |
| >3d | 3 | 5.3% |

## Fee Assumptions

⚠️  **Fee formula not verified against Kalshi statements.**

Current formula: `fee = 0.07 × (price_cents / 100) × contracts`
Applied on both entry fill and settlement fill (0¢ settlement = 0 fee).

_Verify at https://kalshi.com/fees before relying on these numbers._