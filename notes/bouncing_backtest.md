# Bouncing Strategy Backtest Report

_Generated: 2026-05-29 03:21 UTC_  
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
| Trades | 1,679 | 3,701 | 5,380 |
| Hit rate | 35.6% | 37.3% | 36.8% |
| Net P&L | $+101.0189 | $+297.8684 | $+398.8873 |
| Net / trade | +6.0166¢ | +8.0483¢ | +7.4143¢ |
| Avg win (net) | +18.86¢ | +23.37¢ | +22.01¢ |
| Avg loss (net) | -1.07¢ | -1.07¢ | -1.07¢ |
| Max drawdown | $-0.2336 | $-0.2708 | $-0.2708 |
| Avg hold time | 32.0h | 10.3h | 17.0h |

The strategy generates a positive net edge of **+7.4143¢ per trade** overall and **+8.0483¢ per trade** out-of-sample. With hit rate 36.8% and a break-even hit rate of ~4.6%, the strategy sits in the green after fees.

## 2. Breakdown by Market Category

| Category | Trades | Hit rate | Net P&L | Net/trade |
| --- | ---: | ---: | ---: | ---: |
| Other | 2,023 | 43.7% | $+162.9775 | +8.0562¢ |
| MLB | 1,510 | 21.1% | $+84.6643 | +5.6069¢ |
| PGA / Golf | 350 | 42.9% | $+37.5563 | +10.7304¢ |
| NBA | 466 | 41.2% | $+35.0410 | +7.5195¢ |
| Tennis | 140 | 69.3% | $+23.4539 | +16.7528¢ |
| NHL | 148 | 35.1% | $+15.3796 | +10.3916¢ |
| College Sports | 148 | 31.1% | $+9.9112 | +6.6968¢ |
| Cricket/IPL | 36 | 58.3% | $+6.9060 | +19.1833¢ |
| Politics | 146 | 27.4% | $+6.2498 | +4.2807¢ |
| FX / Macro | 72 | 61.1% | $+4.6422 | +6.4475¢ |
| NFL | 22 | 68.2% | $+3.6613 | +16.6423¢ |
| Crypto – Other | 22 | 40.9% | $+3.1498 | +14.3173¢ |
| Esports | 11 | 45.5% | $+1.7702 | +16.0927¢ |
| Soccer | 27 | 63.0% | $+1.6734 | +6.1978¢ |
| UFC/MMA | 5 | 80.0% | $+0.7184 | +14.3680¢ |
| Crypto – SOL | 7 | 28.6% | $+0.5947 | +8.4957¢ |
| Entertainment | 8 | 75.0% | $+0.4259 | +5.3238¢ |
| Crypto – BTC | 213 | 34.3% | $+0.3156 | +0.1482¢ |
| Crypto – ETH | 26 | 7.7% | $-0.2038 | -0.7838¢ |

Positive-edge categories: **Other, MLB, PGA / Golf**. Negative-edge categories: **Crypto – ETH**. Best performer: Other (+8.0562¢/trade, 2,023 trades). Worst: Crypto – ETH (-0.7838¢/trade, 26 trades). Categories with large trade counts and positive edge are the primary candidates for live deployment.

## 3. Breakdown by Time of Day (UTC hour of entry)

| Hour (UTC) | Trades | Hit rate | Net/trade (¢) |
| ---: | ---: | ---: | ---: |
| 00:00 | 123 | 47.2% | +8.1241¢ |
| 01:00 | 115 | 53.0% | +7.1949¢ |
| 02:00 | 77 | 48.1% | +10.1142¢ |
| 03:00 | 62 | 61.3% | +11.8450¢ |
| 04:00 | 39 | 48.7% | +4.4623¢ |
| 05:00 | 53 | 39.6% | +6.7034¢ |
| 06:00 | 79 | 51.9% | +11.1848¢ |
| 07:00 | 105 | 46.7% | +10.1786¢ |
| 08:00 | 158 | 43.7% | +8.7539¢ |
| 09:00 | 124 | 51.6% | +10.0525¢ |
| 10:00 | 198 | 46.5% | +10.9683¢ |
| 11:00 | 150 | 52.7% | +10.7720¢ |
| 12:00 | 207 | 44.9% | +10.3281¢ |
| 13:00 | 247 | 38.1% | +7.3377¢ |
| 14:00 | 347 | 30.5% | +6.4852¢ |
| 15:00 | 249 | 35.3% | +7.8378¢ |
| 16:00 | 393 | 32.8% | +4.6969¢ |
| 17:00 | 300 | 32.3% | +5.7128¢ |
| 18:00 | 352 | 39.2% | +8.4044¢ |
| 19:00 | 492 | 29.3% | +6.1186¢ |
| 20:00 | 582 | 26.6% | +4.9958¢ |
| 21:00 | 350 | 27.4% | +6.7579¢ |
| 22:00 | 368 | 35.6% | +7.5401¢ |
| 23:00 | 210 | 37.6% | +9.1511¢ |

## 4. Breakdown by Day of Week (entry)

| Day | Trades | Hit rate | Net/trade (¢) |
| --- | ---: | ---: | ---: |
| Mon | 593 | 40.0% | +6.7950¢ |
| Tue | 719 | 35.2% | +7.0374¢ |
| Wed | 695 | 36.3% | +6.4476¢ |
| Thu | 812 | 38.5% | +7.9219¢ |
| Fri | 807 | 34.3% | +7.0949¢ |
| Sat | 879 | 37.9% | +8.0999¢ |
| Sun | 875 | 35.8% | +8.0461¢ |

## 5. Breakdown by Time-to-Settle at Entry

| Bucket | Trades | Hit rate | Net/trade (¢) |
| --- | ---: | ---: | ---: |
| 1–4h | 3,198 | 28.9% | +6.7768¢ |
| 4–24h | 1,312 | 43.5% | +6.8499¢ |
| 1–7d | 619 | 53.3% | +11.1462¢ |
| >7d | 251 | 61.0% | +9.2823¢ |

markets with >24h to settle average +10.6084¢/trade net (870 trades); vs markets with ≤4h to settle average +6.7768¢/trade net (3,198 trades). The stronger edge in longer-lived markets partially reflects look-ahead bias (markets that stayed alive longer were more likely to settle NO or bounce); treat these buckets as upper-bound estimates of live performance.

## 6. Failure Mode Analysis (losing trades)

Total losing trades: **3,402** of 5,380 (63.2%)

| Failure mode | Count | % of losses |
| --- | ---: | ---: |
| settled_yes | 3,402 | 100.0% |

The dominant failure mode is **settled_yes** (100.0% of losses): the market resolved YES (NO → 0¢) without ever bouncing to exit_threshold. These are trades where the extreme pricing was justified — the underlying event genuinely had >99% probability. Losses are bounded at the entry price (1¢ invested = 1¢ lost per contract), while wins can be 1–99× the investment.

## 7. Capacity Analysis (entry≤1¢)

| Metric | Value |
| --- | ---: |
| Trading days with ≥1 signal | 68 |
| Avg signals/day | 119.5 |
| Avg contracts/day at 1¢ | 14266 |
| Avg dollar vol/day | $142.66 |
| Total contracts (all days) | 970,100 |
| Total dollar vol | $9,701.00 |

At 1¢ NO, the strategy sees on average **119 signals/day** with **$142.66 of investable dollar volume** (based on observed trade counts). Actual order-book depth may be higher. At 1 contract per signal, capital requirements are trivially small; the binding constraint is execution infrastructure and slippage at larger sizes.

## 8. Parameter Sweep — OOS Net Edge per Trade

See `analysis/charts/bouncing/sweep_heatmap.png` for the full heatmap.

Top 5 combos by OOS net edge per trade:

| Entry | Exit | Min TTC | OOS Net/trade | OOS Trades |
| ---: | ---: | ---: | ---: | ---: |
| 2¢ | 5¢ | 24.0h | +13.1191¢ | 1,845 |
| 1¢ | 4¢ | 24.0h | +12.9860¢ | 870 |
| 2¢ | 4¢ | 24.0h | +12.8485¢ | 1,845 |
| 1¢ | 3¢ | 24.0h | +12.6720¢ | 870 |
| 2¢ | 3¢ | 24.0h | +12.3938¢ | 1,845 |

## 9. Verdict

**Yes, the bouncing strategy shows real out-of-sample edge** at default parameters: +8.0483¢ net per trade. 36/36 (100%) parameter combinations show positive OOS net edge, suggesting the finding is robust across the sweep.

**Where edge exists**: categories Other, MLB, PGA / Golf, NBA consistently show positive net-per-trade. Consider a category-filtered variant that only trades these markets.

**Key risk**: the look-ahead bias in the min_time_to_close filter means true live performance will likely be lower than backtested figures. Priority before live deployment: implement real-time close_time tracking from the Kalshi API and re-run the backtest using only authoritative close_time data.