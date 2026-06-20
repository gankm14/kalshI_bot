# Bouncing Strategy — ML Overlay Evaluation

_Generated: 2026-05-30 19:03 UTC_  
_Signals: 8,229 (train 2,571 / test 5,658) · label = bounced to 3¢ before settle · positive rate 33.0%_  
_Split: train ≤ 2026-04-15 (pos 33.9%) · test > 2026-04-15 (pos 32.6%)_

## 1. Setup

- **Features**: 16 numeric (hour, dow, is_weekend, log_ttc, log_market_age, vol_10m, vol_30m, vol_60m, std_10m, std_30m, std_60m, mom_5m, mom_15m, mom_60m, vol_at_entry_1h, dist_from_vwap) + 26 one-hot category columns.
- **Models**: L2 logistic regression (standardized) and LightGBM.
- **CV**: TimeSeriesSplit (5 folds) inside the train period.
- **Fees**: corrected Kalshi model `0.07·P·(1−P)`, settlement-free, 1 contract.

## 2. Discrimination (holdout)

| Model | CV AUC (train) | Holdout AUC | Avg Precision |
| --- | ---: | ---: | ---: |
| LogReg (L2) | 0.674 ± 0.040 | 0.706 | 0.532 |
| LightGBM | 0.698 ± 0.027 | 0.747 | 0.603 |

Baseline bounce rate (test) = 32.6%. AUC 0.5 = no skill; an honest overlay needs ≳0.6 to be worth the complexity. See `calibration.png`, `pr_curve.png`.

## 3. P&L if we filter on predicted probability

**Unfiltered baseline (test):** 5,658 trades · net $+395.65 · **+6.993¢/trade**.

| Model | Thr | Trades kept | % kept | Net P&L | Net/trade | Bounce rate | Δ total net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| LogReg | 0.4 | 1,585 | 28% | $+196.69 | +12.410¢ | 53.2% | $-198.95 |
| LogReg | 0.5 | 932 | 16% | $+130.33 | +13.984¢ | 58.5% | $-265.31 |
| LogReg | 0.6 | 535 | 9% | $+91.31 | +17.066¢ | 65.0% | $-304.34 |
| LogReg | 0.7 | 282 | 5% | $+54.39 | +19.288¢ | 67.7% | $-341.25 |
| LightGBM | 0.4 | 1,989 | 35% | $+229.57 | +11.542¢ | 54.5% | $-166.07 |
| LightGBM | 0.5 | 1,497 | 26% | $+191.53 | +12.794¢ | 59.4% | $-204.11 |
| LightGBM | 0.6 | 1,065 | 19% | $+150.09 | +14.093¢ | 65.5% | $-245.56 |
| LightGBM | 0.7 | 732 | 13% | $+109.20 | +14.918¢ | 71.4% | $-286.45 |

Best total-net filter: **LightGBM @ 0.4** → $+229.57 (+11.542¢/trade on 1,989 trades), vs baseline $+395.65.

## 4. Which features matter (SHAP, LightGBM)

| Rank | Feature | Mean \|SHAP\| |
| ---: | --- | ---: |
| 1 | log_ttc | 0.5220 |
| 2 | vol_10m | 0.2775 |
| 3 | vol_30m | 0.2551 |
| 4 | mom_5m | 0.2516 |
| 5 | cat_MLB | 0.2489 |
| 6 | dist_from_vwap | 0.1910 |
| 7 | log_market_age | 0.1872 |
| 8 | vol_60m | 0.1830 |
| 9 | mom_60m | 0.1526 |
| 10 | hour | 0.1436 |

Top-5 features: log_ttc, vol_10m, vol_30m, mom_5m, cat_MLB. ✅ 4/5 are economically meaningful (time-to-close / volatility / momentum / volume). See `shap_importance.png`.

`log_ttc` (time-to-close) ranking #1 is the right sign of life: more time to expiry → more chances to bounce. A model whose top driver was an arbitrary category dummy or `hour` would be the red flag; this one is not.

## 5. Why filtering can't lift total P&L (break-even analysis)

- Avg **bounce win** (test): **+23.65¢**  ·  avg **non-bounce** (test): **-1.07¢**.
- Win is ~22× the loss, so the **break-even bounce probability is only 4.33%**.
- The LightGBM model assigns a below-break-even probability to just **4.0%** of test signals — i.e. almost every signal is +EV, so there is essentially nothing to throw away.
- Even the model's **lowest predicted-probability decile** still realizes **+2.65¢/trade** (8.7% bounce rate) — positive. Dropping it forfeits money.

This is the crux: the model *ranks* signals well (AUC ≈ 0.75), but ranking is not enough — to add P&L a filter must find **negative-EV** trades, and at a 4–5% break-even there basically aren't any. Filtering therefore trades volume for a higher average while strictly lowering the total.

## 6. Verdict

**Marginal.** The overlay lifts net-*per-trade* but not total net — it trims volume for a richer average. Useful only if capital, not signal count, is the binding constraint.

The models are real (AUC ≈ 0.71–0.75, sensible SHAP), so this is **not** a case of a broken classifier. It is a case of the *strategy* not needing one: the bounce payoff is so asymmetric (§5) that nearly every signal clears the ~4% break-even, leaving the filter nothing to remove without sacrificing positive-EV upside. The unfiltered strategy is near-optimal by construction.

**Where an overlay *would* earn its keep:** (a) if capital or order-book depth caps how many of the ~120 signals/day you can take, rank by predicted probability and take the top-k — net/trade rises from ~6.9¢ to ~13–16¢; (b) for position **sizing** (bet more on high-prob bounces) rather than binary filtering, which keeps the tail upside while concentrating capital. Neither improves total edge on uncapped capital.

_Charts in `analysis/charts/bounce_ml/`: calibration.png · pr_curve.png · shap_importance.png_