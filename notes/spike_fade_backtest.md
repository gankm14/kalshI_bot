# Backtest Report: SpikeFadeStrategy

_Generated: 2026-06-07 23:25 UTC_  
_Data window: 2024-01-01 → 2026-06-02_  
_Train/test split: train ≤ 2026-05-10 | test > 2026-05-10_

## Data Coverage

Settlement inferred from price convergence in the trades table (final yes_price ≤ 2¢ → NO, ≥ 98¢ → YES, with ≥ 1h inactivity). **72,177** tickers matched; **0** had no exit.

## Summary

| Metric | In-Sample | Out-of-Sample | Overall |
| --- | ---: | ---: | ---: |
| Completed trades | 49,122 | 23,055 | 72,177 |
| Hit rate | 63.0% | 62.6% | 62.9% |
| Gross P&L | $+4,070.52 | $+1,959.93 | $+6,030.45 |
| Total fees | $+992.89 | $+466.81 | $+1,459.70 |
| Net P&L | $+3,077.63 | $+1,493.12 | $+4,570.75 |
| Avg win (net) | $+0.16 | $+0.17 | $+0.17 |
| Avg loss (net) | $-0.11 | $-0.11 | $-0.11 |
| Max drawdown | $-15.84 | $-6.00 | $-6.89 |
| Avg hold time | 4.9h | 2.9h | 4.2h |
| Median hold time | 0.1h | 0.1h | 0.1h |

## P&L by Market Category

| Category | Trades | Hit rate | Net P&L | Avg net/trade |
| --- | ---: | ---: | ---: | ---: |
| MLB | 16,714 | 58.1% | $+1,088.60 | $+0.07 |
| Other | 9,994 | 67.0% | $+831.84 | $+0.08 |
| NBA | 9,122 | 64.8% | $+540.28 | $+0.06 |
| Soccer | 7,419 | 62.2% | $+407.53 | $+0.05 |
| Weather | 6,044 | 64.9% | $+335.88 | $+0.06 |
| Esports | 8,701 | 56.4% | $+265.08 | $+0.03 |
| College Sports | 2,342 | 66.1% | $+179.01 | $+0.08 |
| Politics | 2,191 | 68.6% | $+167.49 | $+0.08 |
| PGA / Golf | 1,587 | 70.4% | $+135.63 | $+0.09 |
| NHL | 1,851 | 64.8% | $+129.83 | $+0.07 |
| UFC/MMA | 859 | 72.4% | $+105.22 | $+0.12 |
| NFL | 526 | 81.9% | $+81.70 | $+0.16 |
| FX / Macro | 1,455 | 64.9% | $+73.50 | $+0.05 |
| WNBA | 669 | 72.0% | $+59.77 | $+0.09 |
| Cricket | 452 | 76.1% | $+56.70 | $+0.13 |
| Baseball – Intl | 672 | 73.2% | $+49.19 | $+0.07 |
| NASCAR | 163 | 74.2% | $+21.88 | $+0.13 |
| Basketball – Intl | 423 | 53.2% | $+12.44 | $+0.03 |
| Index | 849 | 56.3% | $+11.75 | $+0.01 |
| Boxing | 76 | 71.1% | $+9.30 | $+0.12 |
| Entertainment | 68 | 70.6% | $+8.15 | $+0.12 |

## Holding Time Distribution

| Bucket | Count | % of trades |
| --- | ---: | ---: |
| <15min | 44,183 | 61.2% |
| 15–30min | 7,295 | 10.1% |
| 30min–1h | 6,688 | 9.3% |
| 1–2h | 5,533 | 7.7% |
| 2–4h | 2,296 | 3.2% |
| 4–8h | 1,567 | 2.2% |
| 8–24h | 2,619 | 3.6% |
| 1–3d | 1,200 | 1.7% |
| >3d | 796 | 1.1% |

## Fee Assumptions

⚠️  **Fee formula not verified against Kalshi statements.**

Current formula: `fee = 0.07 × (price_cents / 100) × contracts`
Applied on both entry fill and settlement fill (0¢ settlement = 0 fee).

_Verify at https://kalshi.com/fees before relying on these numbers._