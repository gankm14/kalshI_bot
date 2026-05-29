# Backtest Report: BuyAndHoldNoStrategy

_Generated: 2026-05-29 02:58 UTC_  
_Data window: 2024-01-01 → 2026-05-28_  
_Train/test split: train ≤ 2026-04-15 | test > 2026-04-15_

## Data Coverage

Settlement inferred from price convergence in the trades table (final yes_price ≤ 2¢ → NO, ≥ 98¢ → YES, with ≥ 1h inactivity). **163,966** tickers matched; **0** had no exit.

## Summary

| Metric | In-Sample | Out-of-Sample | Overall |
| --- | ---: | ---: | ---: |
| Completed trades | 55,677 | 108,289 | 163,966 |
| Hit rate | 5.0% | 5.6% | 5.4% |
| Gross P&L | $+85,085.00 | $+222,730.00 | $+307,815.00 |
| Total fees | $+32,936.05 | $+70,018.90 | $+102,954.95 |
| Net P&L | $+52,148.95 | $+152,711.10 | $+204,860.05 |
| Avg win (net) | $+89.12 | $+88.99 | $+89.03 |
| Avg loss (net) | $-3.69 | $-3.83 | $-3.78 |
| Max drawdown | $-2,704.35 | $-1,941.11 | $-2,704.35 |
| Avg hold time | 12.0h | 6.1h | 8.1h |
| Median hold time | 0.2h | 0.2h | 0.2h |

## P&L by Market Category

| Category | Trades | Hit rate | Net P&L | Avg net/trade |
| --- | ---: | ---: | ---: | ---: |
| Other | 34,443 | 7.4% | $+97,745.95 | $+2.84 |
| Tennis | 13,975 | 7.0% | $+30,834.45 | $+2.21 |
| MLB | 36,891 | 4.5% | $+23,637.41 | $+0.64 |
| College Sports | 5,221 | 8.0% | $+19,396.97 | $+3.72 |
| PGA / Golf | 1,773 | 10.8% | $+12,829.23 | $+7.24 |
| NHL | 3,204 | 6.8% | $+9,247.56 | $+2.89 |
| Weather | 1,896 | 6.2% | $+7,386.29 | $+3.90 |
| NBA | 15,263 | 4.6% | $+6,091.10 | $+0.40 |
| NFL | 287 | 25.1% | $+5,755.47 | $+20.05 |
| Soccer | 1,682 | 8.1% | $+5,484.26 | $+3.26 |
| Cricket/IPL | 340 | 17.1% | $+4,134.61 | $+12.16 |
| FX / Macro | 880 | 8.6% | $+3,442.84 | $+3.91 |
| Entertainment | 93 | 41.9% | $+3,272.83 | $+35.19 |
| UFC/MMA | 504 | 11.1% | $+3,178.21 | $+6.31 |
| Crypto – Other | 10,287 | 4.8% | $+1,392.64 | $+0.14 |
| Politics | 920 | 4.8% | $+364.12 | $+0.40 |
| Crypto – SOL | 4,559 | 4.4% | $-709.22 | $-0.16 |
| Crypto – ETH | 6,770 | 3.3% | $-5,392.81 | $-0.80 |
| Esports | 4,364 | 1.1% | $-7,800.34 | $-1.79 |
| Crypto – BTC | 20,614 | 3.0% | $-15,431.52 | $-0.75 |

## Holding Time Distribution

| Bucket | Count | % of trades |
| --- | ---: | ---: |
| <15min | 87,338 | 53.3% |
| 15–30min | 19,838 | 12.1% |
| 30min–1h | 23,022 | 14.0% |
| 1–2h | 12,235 | 7.5% |
| 2–4h | 5,140 | 3.1% |
| 4–8h | 3,218 | 2.0% |
| 8–24h | 6,601 | 4.0% |
| 1–3d | 2,983 | 1.8% |
| >3d | 3,591 | 2.2% |

## Fee Assumptions

⚠️  **Fee formula not verified against Kalshi statements.**

Current formula: `fee = 0.07 × (price_cents / 100) × contracts`
Applied on both entry fill and settlement fill (0¢ settlement = 0 fee).

_Verify at https://kalshi.com/fees before relying on these numbers._