# Strategy Exploration Summary

_Generated: 2026-05-30 13:23 UTC_
_Window: 2024-01-01 → 2026-05-28 · train ≤ 2026-04-15_

Strategies ranked by **promising-ness**: tier first (promising → fee-sensitive → thin → kill), then OOS net per trade.
1 contract per trade. Defaults only — no parameter optimization.

| Rank | Strategy | OOS trades | Hit rate | OOS gross/trade | OOS net/trade | OOS net $ | Signals/day | Verdict |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | [overnight_fade](strategy_overnight_fade.md) | 4,463 | 30.6% | +1.43¢ | -0.23¢ | $-10.31 | 102.0 | needs refinement (gross-positive, fees eat it) |
| 2 | [stale_price_reversion](strategy_stale_price_reversion.md) | 73,851 | 66.3% | +4.39¢ | +2.03¢ | $+1,499.35 | 1532.1 | needs refinement (positive but thin) |
| 3 | [pre_settlement_convergence](strategy_pre_settlement_convergence.md) | 1,295,532 | 99.5% | +1.45¢ | +1.32¢ | $+17,093.66 | 25527.5 | needs refinement (positive but thin) |
| 4 | [cross_strike_btc](strategy_cross_strike_btc.md) | 6,109 | 7.9% | +0.75¢ | +0.33¢ | $+20.09 | 154.1 | needs refinement (marginal edge) |
| 5 | [anti_bouncing](strategy_anti_bouncing.md) | 19,609 | 64.3% | -5.01¢ | -5.31¢ | $-1,040.39 | 390.4 | kill (negative edge) |

## Reading the ranking

- **Promising**: net/trade ≥ 3¢ OOS with sample ≥ 20. Move to an order-book / slippage simulator next.
- **Needs refinement (gross-positive, fees eat it)**: the direction is right (gross P&L > 0) but the assumed 7%-per-leg Kalshi fee absorbs the entire edge. Re-test under the verified fee schedule before discarding.
- **Needs refinement (marginal / thin edge)**: net is positive but too small to justify infra. Tighten filters or whitelist categories.
- **Kill**: negative OOS edge even before fees, or too few trades to evaluate.

## Caveats that affect all rows

- Settlement is **inferred** from price convergence + 1h inactivity. 
- The Kalshi fee formula is **unverified** (assumed 7% × price × contracts, both legs).
- Entry assumes a print-through fill; real execution = order-book depth + slippage.