#!/usr/bin/env python3
"""
Run 5 exploratory strategies at default parameters and write 1-page summaries
plus a ranked overview at notes/strategy_summary.md.

Strategies:
  - pre_settlement_convergence
  - anti_bouncing
  - cross_strike_btc
  - stale_price_reversion
  - overnight_fade
"""
from __future__ import annotations

import logging
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from analysis.backtest import Backtester
from analysis.backtest.strategies import (
    AntiBouncingStrategy,
    CrossStrikeBTCStrategy,
    OvernightFadeStrategy,
    PreSettlementConvergenceStrategy,
    StalePriceMeanReversionStrategy,
)

DB_PATH    = ROOT / "data" / "kalshi.duckdb"
NOTES_DIR  = ROOT / "notes"
START      = date(2024, 1, 1)
END        = date(2026, 5, 28)
TRAIN_END  = date(2026, 4, 15)

# (slug, factory, hypothesis)
STRATEGIES = [
    (
        "pre_settlement_convergence",
        lambda: PreSettlementConvergenceStrategy(),
        "In the final 15 minutes of a market's life, extreme YES prices (90–99¢) "
        "and extreme NO prices (1–10¢) don't quite converge. Buy in that band; "
        "hold to settlement.",
    ),
    (
        "anti_bouncing",
        lambda: AntiBouncingStrategy(),
        "INVERSE of bouncing: buy YES at ≥99¢ (equivalent to shorting NO at ≤1¢). "
        "Exit when YES drops below 97¢ or at settlement. If bouncing works, this "
        "should LOSE — it's a sanity check, not a candidate.",
    ),
    (
        "cross_strike_btc",
        lambda: CrossStrikeBTCStrategy(),
        "For KXBTC hourly strike markets in the same expiry window, "
        "P(BTC > strike) must monotonically decrease with strike. When that "
        "ordering is violated (lower strike priced CHEAPER than a higher strike), "
        "buy the underpriced strike and hold to settlement.",
    ),
    (
        "stale_price_reversion",
        lambda: StalePriceMeanReversionStrategy(),
        "A >5¢ yes_price move within 60s on <10 contracts of volume is more "
        "likely a thin-book accident than informed flow. Fade the move; exit at "
        "half-reversion, 30-min timeout, or settlement.",
    ),
    (
        "overnight_fade",
        lambda: OvernightFadeStrategy(),
        "Markets that move >10¢ during low-liquidity US overnight hours "
        "(00:00–06:00 UTC) overshoot. Fade the move during US trading hours "
        "(entry at first trade between 13:00–17:00 UTC). Exit at half-reversion, "
        "21:00 UTC end-of-window, or settlement.",
    ),
]


def _verdict(net_per_trade_c: float, gross_per_trade_c: float,
             n_trades: int, hit_rate: float) -> str:
    if n_trades < 20:
        return "kill (insufficient sample)"
    if net_per_trade_c >= 3:
        return "promising"
    if 1 <= net_per_trade_c < 3:
        return "needs refinement (positive but thin)"
    if 0 <= net_per_trade_c < 1:
        return "needs refinement (marginal edge)"
    # Net negative — distinguish "wrong direction" from "fee-eaten"
    if gross_per_trade_c > 0:
        return "needs refinement (gross-positive, fees eat it)"
    return "kill (negative edge)"


def _write_strategy_report(
    slug: str,
    strategy_name: str,
    hypothesis: str,
    result,
) -> dict:
    df = result._df
    n   = len(df) if not df.empty else 0
    nw  = int(df["is_winner"].sum()) if n else 0
    hit = (nw / n) if n else 0.0
    net = float(df["net_pnl"].sum()) if n else 0.0
    gross = float(df["gross_pnl"].sum()) if n else 0.0
    fees  = float(df["fees"].sum()) if n else 0.0
    npt_c = (net / n * 100) if n else 0.0   # cents per trade
    # OOS / IS slices
    if n:
        oos = df[~df["is_train"]]
        is_ = df[df["is_train"]]
        oos_n = len(oos)
        is_n  = len(is_)
        oos_hit = float(oos["is_winner"].mean()) if oos_n else 0.0
        is_hit  = float(is_["is_winner"].mean())  if is_n  else 0.0
        oos_net = float(oos["net_pnl"].sum())
        is_net  = float(is_["net_pnl"].sum())
        oos_npt_c = (oos_net / oos_n * 100) if oos_n else 0.0
        is_npt_c  = (is_net  / is_n  * 100) if is_n  else 0.0
    else:
        oos_n = is_n = 0
        oos_hit = is_hit = 0.0
        oos_net = is_net = 0.0
        oos_npt_c = is_npt_c = 0.0

    # Capacity: signals/day (using entry_time)
    if n:
        days = df["entry_time"].dt.date.nunique()
        signals_per_day = n / days if days else 0.0
        dollar_vol = float(((df["entry_price"] / 100.0) * df["contracts"]).sum())
        dollars_per_day = dollar_vol / days if days else 0.0
    else:
        days = 0; signals_per_day = 0.0; dollar_vol = 0.0; dollars_per_day = 0.0

    # Exit-reason breakdown
    exit_breakdown = ""
    if n:
        er = df["exit_reason"].value_counts()
        lines = ["| Exit reason | Count | % |", "| --- | ---: | ---: |"]
        for reason, c in er.items():
            lines.append(f"| {reason} | {c:,} | {100*c/n:.1f}% |")
        exit_breakdown = "\n".join(lines)

    # Category breakdown (top 10 by trade count)
    cat_block = ""
    if n:
        cg = (df.groupby("category")
                .agg(n=("net_pnl", "count"),
                     hit=("is_winner", "mean"),
                     net=("net_pnl", "sum"),
                     avg=("net_pnl", "mean"))
                .sort_values("n", ascending=False)
                .head(10))
        if not cg.empty:
            lines = ["| Category | Trades | Hit rate | Net P&L | Net/trade (¢) |",
                     "| --- | ---: | ---: | ---: | ---: |"]
            for cat, row in cg.iterrows():
                lines.append(
                    f"| {cat} | {int(row['n']):,} | {100*row['hit']:.1f}% | "
                    f"${row['net']:+,.2f} | {100*row['avg']:+.2f}¢ |"
                )
            cat_block = "\n".join(lines)

    oos_gpt_c = ((oos_net + float(df.loc[~df["is_train"], "fees"].sum())) / oos_n * 100) if oos_n else 0.0
    verdict = _verdict(oos_npt_c, oos_gpt_c, oos_n, oos_hit)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    body = f"""# Strategy: {strategy_name}

_Generated: {now}_
_Data window: {START} → {END} · train ≤ {TRAIN_END} · test > {TRAIN_END}_
_Defaults — no parameter sweep_

## Hypothesis

{hypothesis}

## Headline numbers

| Metric | In-sample | Out-of-sample | Overall |
| --- | ---: | ---: | ---: |
| Trades | {is_n:,} | {oos_n:,} | {n:,} |
| Hit rate | {100*is_hit:.1f}% | {100*oos_hit:.1f}% | {100*hit:.1f}% |
| Net P&L | ${is_net:+,.2f} | ${oos_net:+,.2f} | ${net:+,.2f} |
| Net / trade | {is_npt_c:+.2f}¢ | {oos_npt_c:+.2f}¢ | {npt_c:+.2f}¢ |
| Gross / trade | — | {oos_gpt_c:+.2f}¢ | — |
| Gross P&L | — | — | ${gross:+,.2f} |
| Total fees | — | — | ${fees:+,.2f} |

## Capacity

| Metric | Value |
| --- | ---: |
| Active days | {days:,} |
| Avg signals/day | {signals_per_day:.1f} |
| Total entry $ vol | ${dollar_vol:,.2f} |
| Avg entry $/day | ${dollars_per_day:.2f} |

At 1 contract per trade, capital requirement is trivial; capacity scales
linearly with order-book depth at each strike.

## Exit-reason distribution

{exit_breakdown or "_(no trades)_"}

## Top categories by trade count

{cat_block or "_(no trades)_"}

## Verdict

**{verdict}**

Net edge (OOS) of **{oos_npt_c:+.2f}¢ / trade** over **{oos_n:,}** trades, hit
rate **{100*oos_hit:.1f}%**. {{rationale}}

## Caveats

- Settlement is inferred from final-trade price (≤2¢ → NO, ≥98¢ → YES) plus
  ≥1h inactivity. Some markets misclassified.
- Fee formula assumes Kalshi 7% × price × contracts (both legs) — unverified
  against actual statements.
- Entry uses last-trade prices; live execution would face order-book depth /
  slippage, especially for the cross-strike and stale-reversion triggers.
"""
    # Rationale line filled separately so we can describe each verdict
    if "promising" in verdict:
        rationale = (f"Gross +{oos_gpt_c:.2f}¢/trade, net +{oos_npt_c:.2f}¢/trade — "
                     "real edge after fees. Worth a follow-up with order-book depth / slippage modelling.")
    elif "gross-positive, fees eat it" in verdict:
        rationale = (f"Gross +{oos_gpt_c:.2f}¢/trade survives but the assumed Kalshi fee (7% × price × contracts) "
                     "absorbs the entire edge. Re-test under the verified fee schedule (potentially per-contract or "
                     "vol-weighted) and consider tighter filters that avoid mid-band entries where fees bite hardest.")
    elif "needs refinement" in verdict:
        rationale = "The signal exists but the per-trade edge is too thin to justify infra. Tighten filters or sub-sample categories."
    elif "kill (insufficient sample)" in verdict:
        rationale = "The trigger is too rare to evaluate. Either loosen filters or drop the idea."
    else:
        rationale = (f"Even gross — i.e. ignoring fees — the strategy loses ({oos_gpt_c:+.2f}¢/trade). "
                     "Direction is wrong. Drop unless useful as an anti-signal.")
    body = body.replace("{rationale}", rationale)

    path = NOTES_DIR / f"strategy_{slug}.md"
    path.write_text(body)
    print(f"  → {path}")

    return {
        "slug":         slug,
        "name":         strategy_name,
        "verdict":      verdict,
        "n":            n,
        "oos_n":        oos_n,
        "oos_hit":      oos_hit,
        "oos_npt_c":    oos_npt_c,
        "oos_gpt_c":    oos_gpt_c,
        "oos_net":      oos_net,
        "signals_day":  signals_per_day,
    }


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    NOTES_DIR.mkdir(parents=True, exist_ok=True)

    bt = Backtester(str(DB_PATH))
    rows: list[dict] = []
    for slug, factory, hypothesis in STRATEGIES:
        strat = factory()
        name = type(strat).__name__
        print(f"\n=== {name} ({slug}) ===")
        result = bt.run(strat,
                        start_date=START,
                        end_date=END,
                        train_end_date=TRAIN_END)
        print(f"  trades={result.total_trades}  hit={100*result.hit_rate:.1f}%  "
              f"net=${result.net_pnl:+,.2f}")
        rows.append(_write_strategy_report(slug, name, hypothesis, result))

    # ── Ranked summary ─────────────────────────────────────────────────────────
    # Rank by OOS net per trade in cents (primary), break ties by OOS trade count.
    # Rank: promising first, then gross-positive (fee-bound), then thin-edge, then kills.
    # Within each tier, sort by OOS net per trade descending.
    def _tier(r):
        v = r["verdict"]
        if v.startswith("promising"): return 0
        if "gross-positive" in v:      return 1
        if v.startswith("needs"):      return 2
        if "insufficient" in v:        return 3
        return 4   # kill (negative edge)
    rows_sorted = sorted(rows, key=lambda r: (_tier(r), -r["oos_npt_c"]))

    lines = ["# Strategy Exploration Summary",
             "",
             f"_Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}_",
             f"_Window: {START} → {END} · train ≤ {TRAIN_END}_",
             "",
             "Strategies ranked by **promising-ness**: tier first (promising → "
             "fee-sensitive → thin → kill), then OOS net per trade.",
             "1 contract per trade. Defaults only — no parameter optimization.",
             "",
             "| Rank | Strategy | OOS trades | Hit rate | OOS gross/trade | OOS net/trade | OOS net $ | Signals/day | Verdict |",
             "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    for i, r in enumerate(rows_sorted, 1):
        lines.append(
            f"| {i} | [{r['slug']}](strategy_{r['slug']}.md) | {r['oos_n']:,} | "
            f"{100*r['oos_hit']:.1f}% | {r['oos_gpt_c']:+.2f}¢ | {r['oos_npt_c']:+.2f}¢ | "
            f"${r['oos_net']:+,.2f} | {r['signals_day']:.1f} | {r['verdict']} |"
        )
    lines += ["",
              "## Reading the ranking",
              "",
              "- **Promising**: net/trade ≥ 3¢ OOS with sample ≥ 20. Move to an order-book / "
              "slippage simulator next.",
              "- **Needs refinement (gross-positive, fees eat it)**: the direction is right "
              "(gross P&L > 0) but the assumed 7%-per-leg Kalshi fee absorbs the entire edge. "
              "Re-test under the verified fee schedule before discarding.",
              "- **Needs refinement (marginal / thin edge)**: net is positive but too small to "
              "justify infra. Tighten filters or whitelist categories.",
              "- **Kill**: negative OOS edge even before fees, or too few trades to evaluate.",
              "",
              "## Caveats that affect all rows",
              "",
              "- Settlement is **inferred** from price convergence + 1h inactivity. ",
              "- The Kalshi fee formula is **unverified** (assumed 7% × price × contracts, both legs).",
              "- Entry assumes a print-through fill; real execution = order-book depth + slippage.",
              ]
    (NOTES_DIR / "strategy_summary.md").write_text("\n".join(lines))
    print(f"\nSummary → {NOTES_DIR/'strategy_summary.md'}")


if __name__ == "__main__":
    main()
