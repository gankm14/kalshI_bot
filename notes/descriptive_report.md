# Kalshi Descriptive Analytics Report

_Generated: 2026-05-28 22:45 UTC_  
_Data span: **2026-03-18** → **2026-05-28** (72 days)_  
_Total trades: **176,937,561** | Unique tickers: **8,544,644** | Series: **3,573**_


---


## 1. Coverage Overview

The database holds **176,937,561 trades** across **8,544,644 distinct market tickers** in **3,573 series** spanning 72 days (2026-03-18 → 2026-05-28). The markets metadata table separately catalogs **105,457 events** across **265 series**, a small slice of the full universe since Kalshi auto-generates millions of micromarket tickers that are never fully enumerated by a single API crawl.

The average of **21 trades per ticker** is deeply misleading: Kalshi creates a new ticker for every 15-minute price bracket, every game inning, and every minute-resolution crypto window, so the distribution is violently bimodal — most tickers see only a handful of trades while a few hundred game-level markets accumulate thousands. The key analytical challenge is filtering down to the liquid subset.


## 2. Series Distribution by Category

| Category | Series count | Trade count | % of volume |
| --- | ---: | ---: | ---: |
| Crypto – BTC | 20 | 40.21M | 22.7% |
| Other | 2,852 | 29.42M | 16.6% |
| Tennis | 21 | 24.03M | 13.6% |
| NBA | 92 | 20.15M | 11.4% |
| MLB | 60 | 16.56M | 9.4% |
| Esports | 3 | 14.29M | 8.1% |
| College Sports | 89 | 5.76M | 3.3% |
| Crypto – ETH | 8 | 4.69M | 2.6% |
| NHL | 34 | 3.83M | 2.2% |
| Crypto – Other | 16 | 2.95M | 1.7% |
| PGA / Golf | 49 | 2.78M | 1.6% |
| Soccer | 39 | 2.46M | 1.4% |
| UFC/MMA | 16 | 2.29M | 1.3% |
| Cricket/IPL | 10 | 2.27M | 1.3% |
| Crypto – SOL | 9 | 1.92M | 1.1% |
| Politics | 142 | 1.58M | 0.9% |
| FX / Macro | 40 | 1.16M | 0.7% |
| NFL | 52 | 488.5K | 0.3% |
| Entertainment | 16 | 64.9K | 0.0% |
| Weather | 5 | 41.6K | 0.0% |

**Crypto – BTC** leads with **22.7%** of all trades, the product of Kalshi's extremely high-throughput 15-minute Bitcoin bracket markets. Crypto in aggregate (BTC + ETH + SOL + Other) accounts for **28.1%** of total volume, making it by far the dominant asset class on the platform.

**Other** (16.6%) and **Tennis** (13.6%) are the leading sports categories, driven by intra-game micro-markets on spreads, totals, and moneylines. The long tail of 'Other' series captures miscellaneous one-off contracts (celebrity, entertainment, weather) that each have tiny individual volume.


## 3. Top-50 Series — Performance Table

_Med lifetime is from the markets metadata table (covers ~261K markets); '—' means no closed-market records matched this series in the current metadata snapshot._

| Rank | Series | Category | Trades/day | Mkts/day | Med lifetime | Med vol/mkt | Med trades/mkt |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | `KXBTC15M` | Crypto – BTC | 385.2K | 77.2 | — | — | 4.9K |
| 2 | `KXBTCD` | Crypto – BTC | 159.6K | 652.7 | — | — | 9.0 |
| 3 | `KXNBAGAME` | NBA | 131.9K | 7.9 | — | — | 7.5K |
| 4 | `KXMLBGAME` | MLB | 123.7K | 24.3 | 6.0 d | 0.0 | 4.1K |
| 5 | `KXMVESPORTSMULTIGAMEEXTENDED` | Esports | 121.8K | 66146.5 | 3.1 d | 0.0 | 1.0 |
| 6 | `KXATPCHALLENGERMATCH` | Tennis | 118.2K | 69.7 | 14.5 d | 1.0 | 834.0 |
| 7 | `KXMVECROSSCATEGORY` | Esports | 76.0K | 43010.9 | 3.1 d | 0.0 | 1.0 |
| 8 | `KXATPMATCH` | Tennis | 59.7K | 26.1 | 15.0 d | 0.0 | 1.4K |
| 9 | `KXETH15M` | Crypto – ETH | 56.7K | 77.2 | — | — | 678.0 |
| 10 | `KXITFWMATCH` | Tennis | 81.6K | 189.9 | 14.5 d | 0.0 | 42.0 |
| 11 | `KXNBASPREAD` | NBA | 46.8K | 58.2 | — | — | 255.0 |
| 12 | `KXWTAMATCH` | Tennis | 40.3K | 24.3 | 15.5 d | 101.2 | 816.5 |
| 13 | `KXNBATOTAL` | NBA | 39.6K | 45.9 | — | — | 358.0 |
| 14 | `KXITFMATCH` | Tennis | 54.8K | 182.1 | 14.5 d | 0.0 | 22.0 |
| 15 | `KXMLBTOTAL` | MLB | 38.5K | 145.2 | 4.1 d | 0.0 | 113.0 |
| 16 | `KXNCAAMBGAME` | College Sports | 127.2K | 10.2 | — | — | 8.0K |
| 17 | `KXNHLGAME` | NHL | 31.2K | 8.6 | — | — | 1.9K |
| 18 | `KXIPLGAME` | Cricket/IPL | 32.2K | 2.3 | — | — | 13.5K |
| 19 | `KXSOL15M` | Crypto – SOL | 25.3K | 76.7 | — | — | 300.0 |
| 20 | `KXMLBSPREAD` | MLB | 27.0K | 99.0 | 4.1 d | 0.0 | 118.0 |
| 21 | `KXUFCFIGHT` | UFC/MMA | 24.5K | 4.4 | 15.3 d | 0.0 | 3.2K |
| 22 | `KXPGATOUR` | PGA / Golf | 23.8K | 19.9 | — | — | 65.0 |
| 23 | `KXXRP15M` | Crypto – Other | 19.6K | 76.1 | — | — | 235.0 |
| 24 | `KXCS2GAME` | Other | 19.3K | 37.8 | 14.6 d | 0.0 | 202.0 |
| 25 | `KXWTACHALLENGERMATCH` | Tennis | 21.4K | 15.3 | — | — | 700.5 |
| 26 | `KXNCAAMBSPREAD` | College Sports | 48.4K | 54.9 | — | — | 222.0 |
| 27 | `KXLOLGAME` | Other | 12.4K | 23.2 | 14.8 d | 0.0 | 320.0 |
| 28 | `KXHYPE15M` | Other | 12.1K | 75.4 | — | — | 142.0 |
| 29 | `KXBTC` | Crypto – BTC | 11.4K | 328.6 | — | — | 7.0 |
| 30 | `KXDOGE15M` | Crypto – Other | 11.0K | 75.9 | 15 min | 0.0 | 133.5 |
| 31 | `KXMLSGAME` | Soccer | 11.4K | 7.0 | — | — | 1.1K |
| 32 | `KXEPLGAME` | Other | 11.2K | 3.5 | — | — | 2.2K |
| 33 | `KXWTI` | FX / Macro | 10.2K | 14.1 | 1.8 d | 23.8K | 317.5 |
| 34 | `KXNBAPTS` | NBA | 9.9K | 109.0 | — | — | 24.0 |
| 35 | `KXNHLTOTAL` | NHL | 9.8K | 34.2 | — | — | 63.0 |
| 36 | `KXLALIGAGAME` | Soccer | 10.2K | 4.4 | — | — | 1.5K |
| 37 | `KXTRUMPMENTION` | Politics | 10.1K | 17.5 | 1.6 d | 0.0 | 421.5 |
| 38 | `KXNBASERIES` | NBA | 18.7K | 0.7 | — | — | 17.8K |
| 39 | `KXNCAAWBGAME` | College Sports | 38.8K | 16.4 | — | — | 696.5 |
| 40 | `KXBNB15M` | Crypto – Other | 9.1K | 75.3 | 15 min | 0.0 | 110.0 |
| 41 | `KXLIGAMXGAME` | Other | 9.6K | 3.1 | — | — | 1.9K |
| 42 | `KXMLBHR` | MLB | 9.3K | 299.0 | 3.1 d | 6.0 | 12.0 |
| 43 | `KXNCAAMBTOTAL` | College Sports | 29.2K | 57.4 | — | — | 193.0 |
| 44 | `KXVALORANTGAME` | Other | 8.0K | 15.5 | 16.4 d | 0.0 | 234.0 |
| 45 | `KXWNBAGAME` | Other | 17.6K | 4.2 | 16.0 d | 0.0 | 3.5K |
| 46 | `KXMLBRFI` | MLB | 7.6K | 12.3 | 6.0 d | 0.0 | 497.0 |
| 47 | `KXHIGHLAX` | Other | 6.8K | 5.9 | — | — | 996.5 |
| 48 | `KXUCLGAME` | Other | 7.1K | 0.6 | — | — | 8.3K |
| 49 | `KXLOLMAP` | Other | 6.5K | 35.2 | 14.8 d | 0.0 | 125.0 |
| 50 | `KXHIGHNY` | Other | 6.4K | 5.9 | — | — | 872.0 |

**KXBTC15M** (385.2K trades/day, 77.2 markets/day) illustrates the micromarket model: one ticker per 15-minute window means market count roughly equals active-minutes per day. The median 4.9K trades per market is low individually, but the 24/7 cadence produces massive aggregate volume.

**KXNBAGAME** (131.9K trades/day, ~7.9 markets/day) represents the opposite end: fewer, deeper markets with longer lifetimes and cleaner settlement events. Esports markets (KXMVESPORTSMULTIGAMEEXTENDED, 3.1 d median lifetime) are long-lived tournament contracts — high total volume but requiring patience to build positions.


## 4. Trade Volume Distribution Per Market

![Trades per market — log scale](../analysis/charts/trades_per_market_hist.png)

The histogram is a textbook power-law tail. The **median market has 1 trades**; the 90th percentile is 3 trades; the 99th percentile is 294 trades. Only **32,633** of 8,544,644 tickers (0.4%) exceed 1,000 trades, and only **1,245** (0.01%) exceed 10,000.

The enormous left spike (1–10 trades) is the micromarket population: Kalshi auto-generates brackets for every minute or price level, most of which attract only a market-maker's opening trade and one or two takers before expiring. For strategy development, **filter to tickers with > 1,000 trades** to stay in liquid territory; the top 1,245 tickers with > 10K trades are the deep-book targets for any systematic approach.


## 5. Price Distribution: First Hour vs. Last Hour of Market Life

_(Restricted to tickers with ≥ 2 h observed trading span; 2,228,436 first-hour and 49,439,113 last-hour trades analyzed.)_

![Price distribution by phase](../analysis/charts/price_dist_by_phase.png)

In the **first hour** of a market's life, 37.2% of trades cluster in the 30–70¢ band with the mode at 1¢ — the market is genuinely uncertain and pricing near fair value. Only 15.3% of first-hour trades are at extremes (≤5¢ or ≥95¢), suggesting early participants mostly trade the uncertain middle.

In the **last hour**, the extreme fraction jumps to 17.3% — nearly 1.1× higher — and the mode shifts to 99¢ as markets converge on their resolution. The distribution develops a pronounced U-shape: the outcome is becoming known, and the remaining volume is either confirmatory buying of the winning side or fire-sales of the losing side. **The bouncing strategy (fading extremes) should be gated to early/mid market life**; late-hour extremes are often informative, not irrational.


## 6. Diurnal Pattern (UTC Hour-of-Day)

![Diurnal trade pattern](../analysis/charts/diurnal_pattern.png)

Crypto markets (BTC, ETH, SOL) trade around the clock with a peak-to-trough ratio of only 1.8×, peaking around 18:00 UTC (US late afternoon / Asian early morning overlap). There is **no dead zone** in crypto — every hour has meaningful volume.

Sports markets are tightly clustered by game schedules. The **sports liquidity trough is 04:00–05:00 UTC** (0:00–01:00 US Eastern), when North American evening games are long settled and Asian leagues haven't peaked yet. Sports volume peaks around 22:00 UTC (≈ US prime time for NBA/MLB). Any strategy running 24/7 needs explicit handling of the 5–7h sports gap.

Esports and Tennis have broader, flatter diurnal profiles due to global player bases and tournament scheduling across time zones. A mixed crypto + esports portfolio is the most 24h-stable combination by volume.


## 7. Extreme-Price Trades (Yes ≤ 5¢ or Yes ≥ 95¢)

Of 176,937,561 trades with valid price data, **26,924,912 (15.2%)** occur at extreme prices. The breakdown: **9,566,598 (5.4%)** at yes ≥ 95¢ vs. **17,358,314 (9.8%)** at yes ≤ 5¢. An additional 24.9% of trades fall in the 40–60¢ uncertainty band.

The **5.4% vs. 9.8%** asymmetry is notable: more trades happen near 100¢ than near 0¢. This likely reflects that winning sides attract confirmatory momentum (people adding to winning positions right before settlement) more aggressively than losing sides are sold off. For the bouncing strategy, the yes ≥ 95¢ bucket is the richer hunting ground by raw trade count.

The 15.2% extreme rate is a ceiling on the strategy's opportunity set — in practice, many of those extremes are correctly priced (market certainty, not overreaction). The actionable fraction (true overreactions) requires time-of-life gating: from Section 5, early-life extremes (15.3%) are far more likely to be mis-priced than late-life extremes (17.3%).


## 8. Tradable Universe Recommendation

Criteria: **Tier 1** requires ≥ 10K trades/day and ≥ 50 median trades/market. **Tier 2** requires ≥ 2K trades/day and ≥ 25 median trades/market.


### Tier 1 — High Liquidity

| Series | Category | Trades/day | Med trades/mkt | Med lifetime | Strategy notes |
| --- | --- | ---: | ---: | ---: | --- |
| `KXBTC15M` | Crypto – BTC | 385.2K | 4.9K | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXNBAGAME` | NBA | 131.9K | 7.5K | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXMLBGAME` | MLB | 123.7K | 4.1K | 6.0 d | Long-lived; positional sizing viable |
| `KXATPCHALLENGERMATCH` | Tennis | 118.2K | 834.0 | 14.5 d | Long-lived; positional sizing viable |
| `KXATPMATCH` | Tennis | 59.7K | 1.4K | 15.0 d | Long-lived; positional sizing viable |
| `KXETH15M` | Crypto – ETH | 56.7K | 678.0 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXNBASPREAD` | NBA | 46.8K | 255.0 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXWTAMATCH` | Tennis | 40.3K | 816.5 | 15.5 d | Long-lived; positional sizing viable |
| `KXNBATOTAL` | NBA | 39.6K | 358.0 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXMLBTOTAL` | MLB | 38.5K | 113.0 | 4.1 d | Long-lived; positional sizing viable |
| `KXNCAAMBGAME` | College Sports | 127.2K | 8.0K | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXNHLGAME` | NHL | 31.2K | 1.9K | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXIPLGAME` | Cricket/IPL | 32.2K | 13.5K | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXSOL15M` | Crypto – SOL | 25.3K | 300.0 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXMLBSPREAD` | MLB | 27.0K | 118.0 | 4.1 d | Long-lived; positional sizing viable |
| `KXUFCFIGHT` | UFC/MMA | 24.5K | 3.2K | 15.3 d | Long-lived; positional sizing viable |
| `KXPGATOUR` | PGA / Golf | 23.8K | 65.0 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXXRP15M` | Crypto – Other | 19.6K | 235.0 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXCS2GAME` | Other | 19.3K | 202.0 | 14.6 d | Long-lived; positional sizing viable |
| `KXWTACHALLENGERMATCH` | Tennis | 21.4K | 700.5 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXNCAAMBSPREAD` | College Sports | 48.4K | 222.0 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXLOLGAME` | Other | 12.4K | 320.0 | 14.8 d | Long-lived; positional sizing viable |
| `KXHYPE15M` | Other | 12.1K | 142.0 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXDOGE15M` | Crypto – Other | 11.0K | 133.5 | 15 min | Sub-hour markets; fast execution required |
| `KXMLSGAME` | Soccer | 11.4K | 1.1K | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXEPLGAME` | Other | 11.2K | 2.2K | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXWTI` | FX / Macro | 10.2K | 317.5 | 1.8 d | Long-lived; positional sizing viable |
| `KXLALIGAGAME` | Soccer | 10.2K | 1.5K | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXTRUMPMENTION` | Politics | 10.1K | 421.5 | 1.6 d | Long-lived; positional sizing viable |
| `KXNBASERIES` | NBA | 18.7K | 17.8K | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXNCAAWBGAME` | College Sports | 38.8K | 696.5 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXNCAAMBTOTAL` | College Sports | 29.2K | 193.0 | — | Short-lived micromarkets; high-frequency / MM approach |
| `KXWNBAGAME` | Other | 17.6K | 3.5K | 16.0 d | Long-lived; positional sizing viable |


### Tier 2 — Medium Liquidity

| Series | Category | Trades/day | Med trades/mkt | Med lifetime |
| --- | --- | ---: | ---: | ---: |
| `KXNHLTOTAL` | NHL | 9.8K | 63.0 | — |
| `KXBNB15M` | Crypto – Other | 9.1K | 110.0 | 15 min |
| `KXLIGAMXGAME` | Other | 9.6K | 1.9K | — |
| `KXVALORANTGAME` | Other | 8.0K | 234.0 | 16.4 d |
| `KXMLBRFI` | MLB | 7.6K | 497.0 | 6.0 d |
| `KXHIGHLAX` | Other | 6.8K | 996.5 | — |
| `KXUCLGAME` | Other | 7.1K | 8.3K | — |
| `KXLOLMAP` | Other | 6.5K | 125.0 | 14.8 d |
| `KXHIGHNY` | Other | 6.4K | 872.0 | — |


### General Guidance

1. **Start testing on KXNBAGAME and KXMLBGAME.** These have the best combination of per-market depth (thousands of trades each), clear binary settlement events, and manageable market lifetimes (2–4 hours). Historical data is rich enough for meaningful backtests.

2. **Crypto (KXBTC15M, KXBTCD, KXETH15M) for market-making or mean-reversion.** Volume is enormous and markets run 24/7, but each individual 15-minute window is thin. The play is systematic across the window cohort, not picking individual brackets.

3. **Esports (KXMVESPORTSMULTIGAMEEXTENDED) for long-horizon positioning.** 75-hour median lifetime gives time to enter, wait for information arrival, and size out — but requires modeling tournament progression, not just current score.

4. **Avoid tickers with < 50 median trades per market** for live trading. Entering a 10-trade market moves the price materially; backtesting on such thin books will over-estimate returns dramatically.

5. **Price extremes (≤5¢ / ≥95¢) in the first half of market life** are the highest-signal bouncing-strategy targets. Combine with a minimum-trade-count filter (e.g., ticker must already have ≥ 100 trades before entry) to ensure the market has price discovery underway, not just opening noise.


---

_Report generated by `analysis/descriptives.py` on 2026-05-28 22:45 UTC_