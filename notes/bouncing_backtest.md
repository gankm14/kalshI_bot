# Bouncing Strategy Backtest Report

_Generated: 2026-05-29 11:20 UTC_  
_Default parameters: entry≤1¢ · exit≥3¢ · ttc≥1.0h · min_age=30min_  
_Data window: 2024-01-01 → 2026-05-28 · train ≤ 2026-04-15 · test > 2026-04-15_  
_Contracts: 1 per trade_

## ⚠️  Methodology Notes

- **Settlement proxy**: market close time is inferred from the last trade time (final yes_price ≥ 98¢ → settled YES, ≤ 2¢ → settled NO, ≥ 1h inactivity). This requires no markets-metadata join but introduces a settlement timing approximation.
- **Look-ahead bias (min_time_to_close)**: The `min_time_to_close` filter compares entry time to the *inferred* settle time, which is not known at entry. This excludes markets that settled YES very quickly after entry, removing some losses and creating a modest upward bias. Results overstate edge by an unknown amount; the bias shrinks as min_time_to_close decreases toward 0.
- **One entry per ticker**: we take only the FIRST qualifying trade per ticker, not every sub-threshold trade. This is conservative.
- **Fees**: `7% × price × contracts` on both legs. Formula unverified.

## 1. Headline Numbers (default params)

| Metric | In-Sample | Out-of-Sample | Overall |
| --- | ---: | ---: | ---: |
| Trades | 1,713 | 3,722 | 5,435 |
| Hit rate | 36.3% | 37.1% | 36.8% |
| Net P&L | $+105.9840 | $+300.5825 | $+406.5665 |
| Net / trade | +6.1870¢ | +8.0758¢ | +7.4805¢ |
| Avg win (net) | +18.92¢ | +23.60¢ | +22.14¢ |
| Avg loss (net) | -1.07¢ | -1.07¢ | -1.07¢ |
| Max drawdown | $-0.2131 | $-0.3531 | $-0.3531 |
| Avg hold time | 32.1h | 10.8h | 17.5h |

The strategy generates a positive net edge of **+7.4805¢ per trade** overall and **+8.0758¢ per trade** out-of-sample. With hit rate 36.8% and a break-even hit rate of ~4.6%, the strategy sits in the green after fees.

## 2. Breakdown by Market Category

| Category | Trades | Hit rate | Net P&L | Net/trade |
| --- | ---: | ---: | ---: | ---: |
| Other | 1,175 | 42.4% | $+100.4690 | +8.5506¢ |
| MLB | 1,515 | 19.9% | $+79.2819 | +5.2331¢ |
| PGA / Golf | 344 | 44.2% | $+37.5461 | +10.9146¢ |
| NBA | 459 | 43.1% | $+36.7434 | +8.0051¢ |
| Tennis | 137 | 70.1% | $+23.9975 | +17.5164¢ |
| NHL | 148 | 36.5% | $+17.2768 | +11.6735¢ |
| Weather | 342 | 41.2% | $+15.7590 | +4.6079¢ |
| NASCAR | 40 | 52.5% | $+11.5876 | +28.9690¢ |
| FX / Macro | 210 | 52.4% | $+11.4984 | +5.4754¢ |
| College Sports | 159 | 31.4% | $+10.5747 | +6.6508¢ |
| Soccer | 67 | 68.7% | $+10.4989 | +15.6700¢ |
| Esports | 144 | 40.3% | $+8.3544 | +5.8017¢ |
| Crypto – Other | 33 | 48.5% | $+7.8030 | +23.6455¢ |
| Politics | 198 | 25.3% | $+7.1535 | +3.6129¢ |
| Cricket | 41 | 61.0% | $+6.5828 | +16.0556¢ |
| Index | 84 | 46.4% | $+5.3787 | +6.4032¢ |
| Baseball – Intl | 24 | 83.3% | $+5.3046 | +22.1025¢ |
| NFL | 22 | 68.2% | $+3.1870 | +14.4864¢ |
| WNBA | 19 | 84.2% | $+2.2519 | +11.8521¢ |
| UFC/MMA | 6 | 66.7% | $+1.8516 | +30.8600¢ |
| Basketball – Intl | 2 | 100.0% | $+1.3643 | +68.2150¢ |
| Entertainment | 12 | 66.7% | $+0.7737 | +6.4475¢ |
| Crypto – BTC | 212 | 33.5% | $+0.6425 | +0.3031¢ |
| Crypto – SOL | 8 | 37.5% | $+0.6119 | +7.6487¢ |
| Boxing | 6 | 66.7% | $+0.2520 | +4.2000¢ |
| Crypto – ETH | 28 | 10.7% | $-0.1787 | -0.6382¢ |

Positive-edge categories: **Other, MLB, PGA / Golf**. Negative-edge categories: **Crypto – ETH**. Best performer: Other (+8.5506¢/trade, 1,175 trades). Worst: Crypto – ETH (-0.6382¢/trade, 28 trades). Categories with large trade counts and positive edge are the primary candidates for live deployment.

## 3. Breakdown by Time of Day (UTC hour of entry)

| Hour (UTC) | Trades | Hit rate | Net/trade (¢) |
| ---: | ---: | ---: | ---: |
| 00:00 | 123 | 48.8% | +9.2810¢ |
| 01:00 | 111 | 52.3% | +7.0654¢ |
| 02:00 | 76 | 50.0% | +11.0322¢ |
| 03:00 | 59 | 62.7% | +11.8554¢ |
| 04:00 | 39 | 46.2% | +4.3908¢ |
| 05:00 | 52 | 36.5% | +8.0869¢ |
| 06:00 | 85 | 48.2% | +9.1053¢ |
| 07:00 | 107 | 46.7% | +9.2556¢ |
| 08:00 | 165 | 46.7% | +9.8645¢ |
| 09:00 | 119 | 50.4% | +9.8321¢ |
| 10:00 | 194 | 49.0% | +12.1657¢ |
| 11:00 | 157 | 51.6% | +10.5106¢ |
| 12:00 | 190 | 46.8% | +11.0151¢ |
| 13:00 | 236 | 38.6% | +8.1945¢ |
| 14:00 | 367 | 30.0% | +6.2357¢ |
| 15:00 | 260 | 36.5% | +7.3751¢ |
| 16:00 | 380 | 31.8% | +4.9652¢ |
| 17:00 | 329 | 34.0% | +6.3502¢ |
| 18:00 | 375 | 37.3% | +7.7340¢ |
| 19:00 | 490 | 29.8% | +5.8651¢ |
| 20:00 | 591 | 26.1% | +4.9490¢ |
| 21:00 | 353 | 28.3% | +6.8231¢ |
| 22:00 | 382 | 36.6% | +8.1180¢ |
| 23:00 | 195 | 35.9% | +8.2634¢ |

## 4. Breakdown by Day of Week (entry)

| Day | Trades | Hit rate | Net/trade (¢) |
| --- | ---: | ---: | ---: |
| Mon | 616 | 39.8% | +6.9075¢ |
| Tue | 713 | 34.2% | +7.2322¢ |
| Wed | 717 | 36.7% | +6.5918¢ |
| Thu | 850 | 38.8% | +7.9740¢ |
| Fri | 810 | 34.9% | +6.7604¢ |
| Sat | 852 | 38.5% | +8.5007¢ |
| Sun | 877 | 35.2% | +8.0073¢ |

## 5. Breakdown by Time-to-Settle at Entry

| Bucket | Trades | Hit rate | Net/trade (¢) |
| --- | ---: | ---: | ---: |
| 1–4h | 3,223 | 29.1% | +6.8781¢ |
| 4–24h | 1,314 | 42.5% | +6.7232¢ |
| 1–7d | 627 | 53.7% | +11.0422¢ |
| >7d | 271 | 62.0% | +10.0763¢ |

markets with >24h to settle average +10.7507¢/trade net (898 trades); vs markets with ≤4h to settle average +6.8781¢/trade net (3,223 trades). The stronger edge in longer-lived markets partially reflects look-ahead bias (markets that stayed alive longer were more likely to settle NO or bounce); treat these buckets as upper-bound estimates of live performance.

## 6. Failure Mode Analysis (losing trades)

Total losing trades: **3,433** of 5,435 (63.2%)

| Failure mode | Count | % of losses |
| --- | ---: | ---: |
| settled_yes | 3,433 | 100.0% |

The dominant failure mode is **settled_yes** (100.0% of losses): the market resolved YES (NO → 0¢) without ever bouncing to exit_threshold. These are trades where the extreme pricing was justified — the underlying event genuinely had >99% probability. Losses are bounded at the entry price (1¢ invested = 1¢ lost per contract), while wins can be 1–99× the investment.

## 7. Capacity Analysis (entry≤1¢)

| Metric | Value |
| --- | ---: |
| Trading days with ≥1 signal | 69 |
| Avg signals/day | 119.0 |
| Avg contracts/day at 1¢ | 14649 |
| Avg dollar vol/day | $146.49 |
| Total contracts (all days) | 1,010,794 |
| Total dollar vol | $10,107.94 |

At 1¢ NO, the strategy sees on average **119 signals/day** with **$146.49 of investable dollar volume** (based on observed trade counts). Actual order-book depth may be higher. At 1 contract per signal, capital requirements are trivially small; the binding constraint is execution infrastructure and slippage at larger sizes.

## 8. Parameter Sweep — OOS Net Edge per Trade

See `analysis/charts/bouncing/sweep_heatmap.png` for the full heatmap.

Top 5 combos by OOS net edge per trade:

| Entry | Exit | Min TTC | OOS Net/trade | OOS Trades |
| ---: | ---: | ---: | ---: | ---: |
| 2¢ | 5¢ | 24.0h | +13.2446¢ | 1,876 |
| 1¢ | 4¢ | 24.0h | +13.0877¢ | 898 |
| 2¢ | 4¢ | 24.0h | +13.0102¢ | 1,876 |
| 1¢ | 3¢ | 24.0h | +12.8285¢ | 898 |
| 2¢ | 3¢ | 24.0h | +12.5739¢ | 1,876 |

## 9. Verdict

**Yes, the bouncing strategy shows real out-of-sample edge** at default parameters: +8.0758¢ net per trade. 36/36 (100%) parameter combinations show positive OOS net edge, suggesting the finding is robust across the sweep.

**Where edge exists**: categories Other, MLB, PGA / Golf, NBA consistently show positive net-per-trade. Consider a category-filtered variant that only trades these markets.

**Key risk**: the look-ahead bias in the min_time_to_close filter means true live performance will likely be lower than backtested figures. Priority before live deployment: implement real-time close_time tracking from the Kalshi API and re-run the backtest using only authoritative close_time data.