# Paper Trading — 2026-06-01

_Generated: 2026-06-02 00:01 UTC · BouncingStrategy · entry≤1¢ → exit≥3¢ · 1 contract · **simulated, no real orders**_

## Signals fired today

- Entry signals: **135**
- Of those, closed so far: **99** (bounced 20, settled 79); still open: **36**
- Mean ML bounce probability at entry: **0.426**

## Realized P&L (trades closed today)

| Metric | Paper (realistic fills) | Backtest-faithful (prints) |
| --- | ---: | ---: |
| Trades closed | 154 | 154 |
| Bounce rate | 14.3% | — |
| Net P&L (total $) | $+1.10 | $+40.41 |
| Net / trade (per contract) | +0.007¢ | +0.262¢ |
| Avg win (net) | $+7.5137 | — |
| Avg loss (net) | $-1.0493 | — |

### Exit-reason breakdown

| Reason | Count | Net P&L |
| --- | ---: | ---: |
| bounce | 22 | $+142.3400 |
| settled_yes | 132 | $-141.2400 |

## Comparison to backtest expectation

- **Backtest expectation**: ~+6.9¢/trade net, ~33% bounce rate.
- **Paper (realistic fills)**: +0.007¢/trade, 14.3% bounce rate.
- **Backtest-faithful on the same signals** (print prices, smooth fee): +0.262¢/trade.
- **Execution gap (slippage + spread + fee rounding)**: +0.255¢/trade — the cost of realistic fills vs print-through.
- Day verdict: **within expectation**. (Single-day samples are noisy; judge on the 14-day aggregate.)

_Reminder: paper trading only. Accumulate ≥14 days before considering real capital, and reconcile the aggregate against backtest before risking money._