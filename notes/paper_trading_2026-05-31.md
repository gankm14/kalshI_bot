# Paper Trading — 2026-05-31

_Generated: 2026-06-01 00:00 UTC · BouncingStrategy · entry≤1¢ → exit≥3¢ · 1 contract · **simulated, no real orders**_

## Signals fired today

- Entry signals: **378**
- Of those, closed so far: **309** (bounced 40, settled 269); still open: **69**
- Mean ML bounce probability at entry: **0.579**

## Realized P&L (trades closed today)

| Metric | Paper (realistic fills) | Backtest-faithful (prints) |
| --- | ---: | ---: |
| Trades closed | 337 | 337 |
| Bounce rate | 12.2% | — |
| Net P&L (total $) | $+270.24 | $+271.64 |
| Net / trade (per contract) | +0.802¢ | +0.806¢ |
| Avg win (net) | $+14.3161 | — |
| Avg loss (net) | $-1.0700 | — |

### Exit-reason breakdown

| Reason | Count | Net P&L |
| --- | ---: | ---: |
| bounce | 41 | $+586.9600 |
| settled_yes | 296 | $-316.7200 |

## Comparison to backtest expectation

- **Backtest expectation**: ~+6.9¢/trade net, ~33% bounce rate.
- **Paper (realistic fills)**: +0.802¢/trade, 12.2% bounce rate.
- **Backtest-faithful on the same signals** (print prices, smooth fee): +0.806¢/trade.
- **Execution gap (slippage + spread + fee rounding)**: +0.004¢/trade — the cost of realistic fills vs print-through.
- Day verdict: **within expectation**. (Single-day samples are noisy; judge on the 14-day aggregate.)

_Reminder: paper trading only. Accumulate ≥14 days before considering real capital, and reconcile the aggregate against backtest before risking money._