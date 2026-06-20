# Paper Trading — 2026-05-30

_Generated: 2026-05-31 00:00 UTC · BouncingStrategy · entry≤1¢ → exit≥3¢ · 1 contract · **simulated, no real orders**_

## Signals fired today

- Entry signals: **203**
- Of those, closed so far: **144** (bounced 15, settled 129); still open: **59**
- Mean ML bounce probability at entry: **0.541**

## Realized P&L (trades closed today)

| Metric | Paper (realistic fills) | Backtest-faithful (prints) |
| --- | ---: | ---: |
| Trades closed | 144 | 144 |
| Bounce rate | 10.4% | — |
| Net P&L (total $) | $+23.65 | $+84.72 |
| Net / trade (per contract) | +0.164¢ | +0.588¢ |
| Avg win (net) | $+10.7787 | — |
| Avg loss (net) | $-1.0700 | — |

### Exit-reason breakdown

| Reason | Count | Net P&L |
| --- | ---: | ---: |
| bounce | 15 | $+161.6800 |
| settled_yes | 129 | $-138.0300 |

## Comparison to backtest expectation

- **Backtest expectation**: ~+6.9¢/trade net, ~33% bounce rate.
- **Paper (realistic fills)**: +0.164¢/trade, 10.4% bounce rate.
- **Backtest-faithful on the same signals** (print prices, smooth fee): +0.588¢/trade.
- **Execution gap (slippage + spread + fee rounding)**: +0.424¢/trade — the cost of realistic fills vs print-through.
- Day verdict: **within expectation**. (Single-day samples are noisy; judge on the 14-day aggregate.)

_Reminder: paper trading only. Accumulate ≥14 days before considering real capital, and reconcile the aggregate against backtest before risking money._