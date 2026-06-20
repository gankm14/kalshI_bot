# Autonomous Strategy Investigation — Findings

_Generated: 2026-05-30 · author: Claude (full-autonomy run)_
_Data: 177M trades, 8.54M tickers, 2026-03-18 → 2026-05-28; backtest window 2024-01-01 → 2026-05-28, train ≤ 2026-04-15._

## TL;DR

1. **The fee model was wrong, and it was hiding everything.** Every strategy in the
   prior pass came back "gross-positive, fees eat it" — a tell that the cost model,
   not the ideas, was broken. Fixed it (see §1). This single correction flips the
   entire leaderboard.
2. **One strategy is robustly profitable after correct fees AND realistic slippage:
   `BouncingStrategy`** (buy NO at 1¢ on a heavy favorite, exit on any bounce to NO≥3¢).
   **+8.1¢/trade OOS, +6.1¢ after 1¢/leg slippage**, and it survives removal of the
   look-ahead filter and worst-case 1-contract fees. (§3)
3. **Two strategies looked profitable but are mirages — I debunked my own results:**
   - `FavoriteLongshotFade` looked like +3–5¢ edge on "authoritative" data, but that
     data was **82% one market series** (a metadata-coverage artifact). On the
     representative universe it is **−EV** (91% NO-win at a 92¢ entry). (§4)
   - `StaleReversion` shows +2¢/trade but it is **bid-ask-bounce capture that dies at
     ~1¢/leg slippage** — an illusion for a taker. (§5)
4. Net honest conclusion: **pursue Bouncing**; treat the rest as dead or maker-only.

---

## 1. The fee correction (the key enabling discovery)

The previous `fees.py` charged `0.07 × price × contracts` on **both** legs, including
settlement. Two errors:

| Bug | Reality |
| --- | --- |
| Fee ∝ `price` | Kalshi's formula is `0.07 × C × P × (1−P)` — **∝ P·(1−P)**, which collapses to ≈0 at the price extremes. |
| Settlement charged a fee | Settlement is **free**; fees are charged only on trades (entry, or early-exit sells). |

Magnitude of the error at the prices these strategies actually trade:

| Price | Old fee/leg | Correct fee/contract | Old overstatement |
| ---: | ---: | ---: | ---: |
| 1¢ / 99¢ | 0.07¢ / 6.93¢ | ~0.07¢ | up to **~100×** |
| 95¢ | 6.65¢ | ~0.33¢ | **~20×** |
| 50¢ | 3.50¢ | 1.75¢ | 2× |

Because every strategy here lives at the extremes (1¢ NO entries, 90–99¢ convergence
entries), the old model overstated costs by 1–2 orders of magnitude. Corrected model
is in `analysis/backtest/fees.py`; the engine now passes the exit reason so
hold-to-settlement legs are free (`engine.py: is_settlement_reason`). A `fee_round_up`
flag toggles the real per-order ceil-to-cent (penalizes 1-contract orders) vs. the
smooth at-scale per-contract fee.

> ⚠️ The 7% rate and the P·(1−P) form are from Kalshi's public schedule but are still
> worth confirming against live statements before sizing up.

---

## 2. How the hunt was run

For each candidate: run through the backtest engine over the full window with an
IS/OOS split, then stress it on three axes that kill fake edges:

- **Slippage** — subtract `S` cents per leg (taker pays the spread). Real edges have
  wins large relative to `S`; spread-capture illusions die at `S≈1¢`.
- **Look-ahead** — several strategies use an *inferred* settle time (last-trade price
  + 1h inactivity). Where a filter depends on it, re-run with the filter removed.
- **Selection / coverage bias** — cross-check inferred outcomes against the
  authoritative `markets` table, and check whether that authoritative sample is
  *representative* (it often isn't).

---

## 3. ✅ WINNER — `BouncingStrategy`

**Trade:** buy NO at ≤1¢ on a heavy favorite (YES≈99¢); exit at the first subsequent
trade where NO≥3¢ (favorite wobbles to ≤97¢), else lose the 1¢ at settlement.

**Why it works:** a 1¢ NO is almost-free optionality with a **bounded 1¢ downside** and
a large upside — favorites at 99¢ routinely dip to 97¢ on intraday noise, letting the
holder exit at 3¢+. Winning bounces average **+22.9¢ net**; it bounces ~33–37% of the
time. **Positive skew** (small frequent losses, large rare wins) is what makes it
slippage-resistant.

**Numbers (corrected fees, OOS):**

| Cut | OOS net/trade |
| --- | ---: |
| Headline (ttc≥1h filter) | **+8.07¢** |
| + 1¢/leg slippage | +6.07¢ |
| + 2¢/leg slippage | +4.01¢ |
| + 3¢/leg slippage | +2.01¢ |
| **Look-ahead filter removed (ttc≥0)** | **+6.93¢** |
| ...that, + 1¢/leg slippage | +4.93¢ |
| Worst-case 1-contract ceil fees | +5.74¢ |

The look-ahead filter (`min_time_to_close>1h`, which uses the inferred settle time)
*does* inflate the headline — edge rises to +10¢ at ttc≥4h — but with the filter
**entirely removed** the strategy still nets **+6.9¢/trade (+4.9¢ after slippage)**, so
the edge is real, not manufactured by hindsight. The settled-YES losses use inferred
settlement, but they're capped at the 1¢ entry, so inference error there is bounded and
negligible. The winning bounce exits use real trade prints.

**Capacity:** ~8,200 signals over the window (~120/day) at ttc≥0; tiny notional per
trade (1¢ entries) but scalable in contract count. Binding constraint is NO-side depth
at 1¢ and fill quality on the 3¢ exit, not capital.

**Recommendation:** this is the one to take forward. Next step is an order-book / fill
simulator (the backtest assumes print-through fills) and live paper trading. Detailed
parameter sweep already exists in `notes/bouncing_backtest.md`.

---

## 4. ❌ DEBUNKED — `FavoriteLongshotFade` (a metadata-coverage mirage)

**Trade tested:** buy NO when YES ∈ [2,10]¢ (a longshot), hold to settlement — the
classic favorite-longshot bias (longshots are overpriced; fade them).

**Why it looked great:** validated against the authoritative `markets` table it showed
**99.3% NO-win at 96¢ entry → +3–5¢ edge**, robust across every time-to-close bucket
(~5,300 settled trades). I was ready to call it a winner.

**Why it's false:** that "authoritative" sample is **82% a single series**
(`KXMVESPORTSMULTIGAMEEXTENDED`) plus `KXMVECROSSCATEGORY` — the only series Kalshi's
settlement API happened to cover. Those specific series settle NO 98.7%. On the
**representative** universe (147K trades; settlement inference independently verified
**99.8% accurate** on overlapping tickers), longshots settle NO only **~91%** — and at a
~92¢ NO entry, a 91% win rate is **−EV (−2.6¢ gross, −3.5¢ OOS net)**. Category detail:

| Category | NO-win | Net/trade |
| --- | ---: | ---: |
| MLB | 87.8% | −5.6¢ |
| NBA | 87.1% | −5.8¢ |
| Tennis | 86.1% | −6.5¢ |
| Esports | 94.3% | −1.6¢ |
| FX/Macro | 97.5% | +2.6¢ (small n) |

**Lesson:** when an "authoritative" validation disagrees with a large biased sample,
check whether the *authoritative* sample is representative. Here it wasn't — coverage
itself was the selection. The strategy file (`strategies/longshot_fade.py`) is kept as a
documented negative result; the edge exists only in select MVE series, not market-wide.

---

## 5. ❌ DEBUNKED — `StaleReversion` (taker-infeasible spread capture)

**Trade tested:** a >5¢ YES move in 60s on <10 contracts → fade it; exit at
half-reversion / 30-min timeout / settlement. Looked good: **+2.06¢/trade OOS, 66% hit,
settlement-independent** (96% of exits use real prints, so no inference bias — its one
virtue).

**Why it's false:** the entire gross profit is `half_reversion` exits at **98.2% "hit"**
— which is near-tautological because the exit is *defined* as "price reverted halfway."
The trigger is a <10-contract move, i.e. the price bouncing between bid and ask. The
strategy is trying to **capture the spread**, but a taker **pays** it. Slippage proof:

| Slippage/leg | OOS net/trade |
| ---: | ---: |
| 0¢ | +2.06¢ |
| 0.5¢ | +1.06¢ |
| **1.0¢** | **+0.06¢** (breakeven) |
| 2.0¢ | −1.94¢ |

It breaks even at exactly 1¢/leg — the signature of a spread illusion. The `timeout_30m`
exits (32% of trades) bleed −16.5¢ each; the strategy is net-positive only because
reversions outnumber timeouts. **Viable only as a maker** (post limit orders, get paid
the spread), which can't be validated without order-book data. Not pursued as a taker.

---

## 6. Consolidated ranking (corrected fees)

| Rank | Strategy | OOS trades | OOS hit | OOS net/t | After 1¢/leg slip | Status |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 1 | **Bouncing** | 3,629 | 36.5% | **+8.07¢** | **+6.07¢** | ✅ pursue |
| 2 | StaleReversion | 73,810 | 66.4% | +2.06¢ | +0.06¢ | ❌ maker-only spread illusion |
| 3 | PreSettleConverg | 1,295,479 | 99.5% | +1.32¢ | −0.68¢ | ❌ slippage + coverage bias |
| 4 | CrossStrikeBTC | 6,113 | 7.9% | +0.37¢ | −1.63¢ | ❌ too thin |
| 5 | OvernightFade | 4,458 | 30.2% | −0.28¢ | −2.28¢ | ❌ kill |
| 6 | LongshotFade | 107,175 | 90.8% | −3.52¢ | −5.52¢ | ❌ kill (mirage, §4) |
| 7 | AntiBouncing | 19,602 | 64.3% | −5.27¢ | −7.27¢ | ❌ kill (sanity check — correctly loses) |

`AntiBouncing` losing even after the fee fix is the control that confirms the harness
isn't just making everything look good: the inverse of the winner correctly loses.

---

## 7. What to do next

1. **Bouncing → order-book simulator.** The only open risk is fill quality (the
   backtest assumes you trade at the print). Replay quotes, model the 1¢-buy / 3¢-sell
   fills, then paper trade. Edge has ~5¢ of slippage headroom, so the bar is low.
2. **Verify the fee schedule** against a real Kalshi statement. Everything here hinges
   on `0.07·P·(1−P)` settlement-free. If the real schedule differs, re-rank.
3. **StaleReversion as a maker** is the one debunked idea worth a second look *if* a
   quote feed becomes available — it has genuine gross edge, just on the wrong side of
   the spread for a taker.
4. Drop LongshotFade, OvernightFade, CrossStrike, AntiBouncing.
