# Paper Trading — 2026-06-02

_Generated: 2026-06-03 00:00 UTC · BouncingStrategy · entry≤1¢ → exit≥3¢ · 1 contract · **simulated, no real orders**_

## Signals fired today

- Entry signals: **252**
- Of those, closed so far: **219** (bounced 32, settled 187); still open: **33**
- Mean ML bounce probability at entry: **0.381**

## Realized P&L (trades closed today)

| Metric | Paper (realistic fills) | Backtest-faithful (prints) |
| --- | ---: | ---: |
| Trades closed | 240 | 240 |
| Bounce rate | 16.2% | — |
| Net P&L (total $) | $-77.93 | $-59.85 |
| Net / trade (per contract) | -0.325¢ | -0.249¢ |
| Avg win (net) | $+4.1812 | — |
| Avg loss (net) | $-1.0430 | — |

### Exit-reason breakdown

| Reason | Count | Net P&L |
| --- | ---: | ---: |
| bounce | 39 | $+137.1400 |
| settled_yes | 201 | $-215.0700 |

## Comparison to backtest expectation

- **Backtest expectation**: ~+6.9¢/trade net, ~33% bounce rate.
- **Paper (realistic fills)**: -0.325¢/trade, 16.2% bounce rate.
- **Backtest-faithful on the same signals** (print prices, smooth fee): -0.249¢/trade.
- **Execution gap (slippage + spread + fee rounding)**: +0.075¢/trade — the cost of realistic fills vs print-through.
- Day verdict: **DIVERGENT — investigate**. (Single-day samples are noisy; judge on the 14-day aggregate.)

_Reminder: paper trading only. Accumulate ≥14 days before considering real capital, and reconcile the aggregate against backtest before risking money._