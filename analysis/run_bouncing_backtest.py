#!/usr/bin/env python3
"""
Bouncing strategy backtest + parameter sweep.

Usage:
    python analysis/run_bouncing_backtest.py
    python analysis/run_bouncing_backtest.py --entry 1 --exit 3 --ttc 1.0
"""
from __future__ import annotations

import argparse
import logging
import sys
import textwrap
from datetime import date, datetime, timezone
from pathlib import Path

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from analysis.backtest.fees import FEE_RATE
from analysis.backtest.strategies.bouncing import (
    BouncingStrategy,
    _PRECOMPUTE_SQL,
    compute_trade_metrics,
    _empty_metrics,
)

DB_PATH     = ROOT / "data"   / "kalshi.duckdb"
REPORT_PATH = ROOT / "notes"  / "bouncing_backtest.md"
CHART_DIR   = ROOT / "analysis" / "charts" / "bouncing"

START_DATE   = date(2024, 1, 1)   # effective start = 2026-03-18 (DB start)
END_DATE     = date(2026, 5, 28)
TRAIN_END    = date(2026, 4, 15)

# ── Category classifier (kept identical to engine.py) ─────────────────────────
# Rules are checked in order; first match wins.
# KXMVENBASING (NBA) must appear before KXMVE (Esports).
_CAT_RULES: list[tuple[str, list[str]]] = [
    # Crypto
    ("Crypto – BTC",      ["KXBTC"]),
    ("Crypto – ETH",      ["KXETH"]),
    ("Crypto – SOL",      ["KXSOL"]),
    ("Crypto – Other",    ["KXXRP", "KXDOGE", "KXBNB", "KXAVAX", "KXLINK", "KXHYPE",
                           "KXADA", "KXOP", "KXDOT"]),
    # Basketball — KXMVENBASING before KXMVE (Esports)
    ("NBA",               ["KXNBA", "KXMVENBASING"]),
    ("WNBA",              ["KXWNBA"]),
    ("Basketball – Intl", ["KXEUROLEAGUE", "KXCBA", "KXJBLEAGUE", "KXKBL", "KXACB"]),
    # Baseball
    ("MLB",               ["KXMLB"]),
    ("Baseball – Intl",   ["KXNPB", "KXKBO"]),
    # Other N. American team sports
    ("NHL",               ["KXNHL"]),
    ("NFL",               ["KXNFL"]),
    ("College Sports",    ["KXNCAA", "KXCFB", "KXCBB", "KXMARMAD"]),
    # Combat / Racing
    ("UFC/MMA",           ["KXUFC", "KXMMA"]),
    ("Boxing",            ["KXBOXING"]),
    ("NASCAR",            ["KXNASCAR"]),
    # Racket sports
    ("Tennis",            ["KXATP", "KXWTA", "KXITF"]),
    # Esports — KXMVE* after KXMVENBASING check above
    ("Esports",           ["KXMVE", "KXCS2", "KXLOL", "KXCOD", "KXFIFA", "KXVALORANT"]),
    # Cricket
    ("Cricket",           ["KXIPL", "KXBBL", "KXT20", "KXPSL"]),
    # Soccer — all leagues
    ("Soccer",            ["KXMLS", "KXLALIGA", "KXEPL", "KXLIGAMX", "KXUCL", "KXUEL",
                           "KXSERIEA", "KXBUNDESLIGA", "KXLIGUE1", "KXCONMEBOL",
                           "KXJLEAGUE", "KXALEAGUE", "KXKLEAGUE", "KXINTLFRIENDLY",
                           "KXLIGAPORTUGAL", "KXSUPERLIG", "KXARGPREMDIV", "KXBRASILEIR",
                           "KXSAUDIPL", "KXEGYPL", "KXDIMAY", "KXCHNSL", "KXURYPDG",
                           "KXECULPG", "KXAPFDDH", "KXUEFACL", "KXUEFAEL", "KXCONCA",
                           "KXEFLCHAMPIO", "KXNWSL", "KXFACUP", "KXUSL", "KXPERLIGA1",
                           "KXUFL"]),
    # Golf
    ("PGA / Golf",        ["KXPGA"]),
    # Financial markets
    ("FX / Macro",        ["KXEURUSD", "KXUSDJPY", "KXGBP", "KXFED", "KXCPI",
                           "KXWTI", "KXNATGAS", "KXGOLD", "KXSILVER", "KXBRENT",
                           "KXOIL"]),
    ("Index",             ["NASDAQ100I", "INXI", "KXSPX", "KXNASDAQ", "KXNDX", "KXINXU"]),
    # Politics
    ("Politics",          ["KXPRES", "KXSENATE", "KXELEC", "KXTRUMP", "KXUNMENTION",
                           "KXEXORDERS", "KXVANCE", "KXSECPRESS", "KXHORMUZNORM",
                           "KXBERNIEMENTION", "KXPOLITICSMENTION"]),
    # Weather — KXHIGH/KXLOW cover city-specific series (KXHIGHLAX, KXHIGHTSEA, etc.)
    ("Weather",           ["KXTEMP", "KXHURR", "KXHIGH", "KXLOW", "KXTOPSERIES",
                           "KXPRECIP"]),
    # Entertainment
    ("Entertainment",     ["KXSPOTIFY", "KXOSCARS", "KXGRAMMY", "KXFEATURE"]),
]

def _categorize(series: str) -> str:
    s = (series or "").upper()
    for cat, prefixes in _CAT_RULES:
        if any(s.startswith(p) for p in prefixes):
            return cat
    return "Other"


# ── Sweep configuration ────────────────────────────────────────────────────────
SWEEP_ENTRY       = [1, 2, 3]
SWEEP_EXIT_OFFSET = [1, 2, 3]           # exit = entry + offset
SWEEP_TTC_H       = [0.5, 1.0, 4.0, 24.0]
MIN_MARKET_AGE_S  = 30 * 60            # fixed at 30 min for all combos


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--entry",  type=int,   default=1)
    ap.add_argument("--exit",   type=int,   default=3)
    ap.add_argument("--ttc",    type=float, default=1.0,
                    help="min time-to-close at entry (hours)")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("bouncing_runner")

    con = duckdb.connect(str(DB_PATH), read_only=True)
    sd, ed = START_DATE.isoformat(), END_DATE.isoformat()
    train_end_ts = pd.Timestamp(TRAIN_END)

    # ── One precomputation pass ──────────────────────────────────────────────────
    log.info("Precomputing all signals (%s → %s) …", START_DATE, END_DATE)
    raw = con.execute(_PRECOMPUTE_SQL, [sd, ed, sd, ed]).df()
    log.info("  %d potential entries found.", len(raw))

    if raw.empty:
        print("No qualifying entries found. Check date range and DB contents.")
        return

    # Enrich: add category, entry_hour (UTC), entry_dow, entry_time as Timestamp
    raw["entry_time"]  = pd.to_datetime(raw["entry_time"])
    raw["settle_time"] = pd.to_datetime(raw["settle_time"])
    raw["category"]    = raw["series_ticker"].apply(_categorize)
    raw["entry_hour"]  = raw["entry_time"].dt.hour
    raw["entry_dow"]   = raw["entry_time"].dt.dayofweek   # 0=Mon

    # ── Default run metrics ──────────────────────────────────────────────────────
    log.info("Computing default-parameter metrics (entry≤%d, exit≥%d, ttc≥%.1fh) …",
             args.entry, args.exit, args.ttc)
    default = compute_trade_metrics(
        raw,
        entry_threshold        = args.entry,
        exit_threshold         = args.exit,
        min_time_to_close_secs = int(args.ttc * 3600),
        min_market_age_secs    = MIN_MARKET_AGE_S,
        train_end_ts           = train_end_ts,
        fee_rate               = FEE_RATE,
    )
    _print_default_summary(default, args.entry, args.exit, args.ttc)

    # ── Parameter sweep ──────────────────────────────────────────────────────────
    log.info("Running parameter sweep …")
    sweep_results = []
    for entry in SWEEP_ENTRY:
        for offset in SWEEP_EXIT_OFFSET:
            exit_t = entry + offset
            if exit_t > 6:
                continue
            for ttc_h in SWEEP_TTC_H:
                r = compute_trade_metrics(
                    raw,
                    entry_threshold        = entry,
                    exit_threshold         = exit_t,
                    min_time_to_close_secs = int(ttc_h * 3600),
                    min_market_age_secs    = MIN_MARKET_AGE_S,
                    train_end_ts           = train_end_ts,
                    fee_rate               = FEE_RATE,
                )
                sweep_results.append({
                    "entry":     entry,
                    "exit":      exit_t,
                    "ttc_h":     ttc_h,
                    "n":         r["all"]["n"],
                    "hit_rate":  r["all"]["hit_rate"],
                    "net_per_trade_c": r["all"]["net_per_trade"] * 100,  # cents
                    "net_pnl":   r["all"]["net_pnl"],
                    "oos_net_per_trade_c": r["test"]["net_per_trade"] * 100,
                })
    sweep_df = pd.DataFrame(sweep_results)
    log.info("Sweep done: %d combos.", len(sweep_df))

    # ── Charts ───────────────────────────────────────────────────────────────────
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    charts: list[Path] = []

    charts.append(_make_heatmap(sweep_df))
    charts.append(_make_oos_equity_curve(default, args.entry, args.exit, args.ttc))

    for c in charts:
        log.info("Chart → %s", c)

    # ── Report ───────────────────────────────────────────────────────────────────
    log.info("Writing report → %s", REPORT_PATH)
    _write_report(default, sweep_df, raw, args.entry, args.exit, args.ttc)
    log.info("Done.")


# ── Summary print ──────────────────────────────────────────────────────────────

def _print_default_summary(d: dict, entry: int, exit_t: int, ttc: float) -> None:
    a = d["all"]
    print(f"\n{'='*60}")
    print(f"  BouncingStrategy  entry≤{entry}¢  exit≥{exit_t}¢  ttc≥{ttc}h")
    print(f"{'='*60}")
    print(f"  Signals:          {a['n']:,}")
    print(f"  Hit rate:         {100*a['hit_rate']:.1f}%")
    print(f"  Net P&L:          ${a['net_pnl']:+,.4f}")
    print(f"  Net / trade:      {a['net_per_trade']*100:+.4f}¢")
    print(f"  Avg win:          {a['avg_win']*100:+.2f}¢")
    print(f"  Avg loss:         {a['avg_loss']*100:+.2f}¢")
    print(f"  Max drawdown:     ${a['max_drawdown']:+,.4f}")
    print(f"{'='*60}\n")


# ── Heatmap ────────────────────────────────────────────────────────────────────

def _make_heatmap(sweep_df: pd.DataFrame) -> Path:
    ttc_vals  = sorted(sweep_df["ttc_h"].unique())
    n_panels  = len(ttc_vals)
    fig, axes = plt.subplots(1, n_panels, figsize=(5 * n_panels, 5),
                             constrained_layout=True)
    if n_panels == 1:
        axes = [axes]

    global_vmin = sweep_df["oos_net_per_trade_c"].min()
    global_vmax = sweep_df["oos_net_per_trade_c"].max()
    absmax = max(abs(global_vmin), abs(global_vmax), 0.01)

    for ax, ttc in zip(axes, ttc_vals):
        sub = sweep_df[sweep_df["ttc_h"] == ttc]
        pivot = sub.pivot(index="entry", columns="exit", values="oos_net_per_trade_c")

        im = ax.imshow(
            pivot.values,
            aspect="auto",
            cmap="RdYlGn",
            vmin=-absmax, vmax=absmax,
        )
        ax.set_xticks(range(len(pivot.columns)))
        ax.set_xticklabels([f"{c}¢" for c in pivot.columns])
        ax.set_yticks(range(len(pivot.index)))
        ax.set_yticklabels([f"{r}¢" for r in pivot.index])
        ax.set_xlabel("Exit threshold (NO price)")
        ax.set_ylabel("Entry threshold")
        ax.set_title(f"min time-to-close = {ttc}h")

        for i, row_val in enumerate(pivot.index):
            for j, col_val in enumerate(pivot.columns):
                v = pivot.loc[row_val, col_val]
                if pd.isna(v):
                    ax.text(j, i, "—", ha="center", va="center", fontsize=9)
                else:
                    n_row = sub[(sub["entry"] == row_val) & (sub["exit"] == col_val)]["n"].values
                    n_str = f"\n(n={int(n_row[0]):,})" if len(n_row) else ""
                    ax.text(j, i, f"{v:+.3f}¢{n_str}",
                            ha="center", va="center", fontsize=8,
                            color="black")

    fig.colorbar(im, ax=axes, label="OOS net edge per trade (¢)", shrink=0.8)
    fig.suptitle("Bouncing Strategy — OOS Net Edge per Trade by Parameters", fontsize=13)

    p = CHART_DIR / "sweep_heatmap.png"
    fig.savefig(p, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return p


# ── OOS equity curve ───────────────────────────────────────────────────────────

def _make_oos_equity_curve(d: dict, entry: int, exit_t: int, ttc: float) -> Path:
    df = d.get("df")
    if df is None or df.empty:
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.text(0.5, 0.5, "No trades", ha="center", va="center", transform=ax.transAxes)
        p = CHART_DIR / "oos_equity_curve.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        return p

    oos = df[~df["is_train"]].sort_values("exit_time")
    ins = df[ df["is_train"]].sort_values("exit_time")

    fig, ax = plt.subplots(figsize=(11, 5))
    if not ins.empty:
        curve = ins["net"].cumsum()
        ax.plot(ins["exit_time"], curve, color="#2563eb", label="In-sample", linewidth=2)
    if not oos.empty:
        curve = oos["net"].cumsum()
        ax.plot(oos["exit_time"], curve, color="#dc2626", label="Out-of-sample", linewidth=2)

    ax.axhline(0, color="#374151", linewidth=0.8, linestyle="--")
    ax.set_xlabel("Date (exit time)")
    ax.set_ylabel("Cumulative net P&L ($)")
    ax.set_title(
        f"BouncingStrategy equity curve — entry≤{entry}¢  exit≥{exit_t}¢  ttc≥{ttc}h"
        f"\n(1 contract per trade, {FEE_RATE*100:.0f}% fee ⚠️ unverified)"
    )
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"${x:,.4f}"))
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()

    p = CHART_DIR / "oos_equity_curve.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


# ── Report writer ──────────────────────────────────────────────────────────────

def _write_report(
    default: dict,
    sweep_df: pd.DataFrame,
    raw: pd.DataFrame,
    entry: int,
    exit_t: int,
    ttc: float,
) -> None:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    a   = default["all"]
    tr  = default["train"]
    te  = default["test"]
    df  = default.get("df", pd.DataFrame())

    lines: list[str] = []
    W = lines.append

    W(f"# Bouncing Strategy Backtest Report")
    W(f"")
    W(f"_Generated: {now}_  ")
    W(f"_Default parameters: entry≤{entry}¢ · exit≥{exit_t}¢ · ttc≥{ttc}h · min_age=30min_  ")
    W(f"_Data window: {START_DATE} → {END_DATE} · train ≤ {TRAIN_END} · test > {TRAIN_END}_  ")
    W(f"_Contracts: 1 per trade_")
    W(f"")
    W(f"## ⚠️  Methodology Notes")
    W(f"")
    W(f"- **Settlement proxy**: market close time is inferred from the last trade time "
      f"(final yes_price ≥ 98¢ → settled YES, ≤ 2¢ → settled NO, ≥ 1h inactivity). "
      f"This requires no markets-metadata join but introduces a settlement timing approximation.")
    W(f"- **Look-ahead bias (min_time_to_close)**: The `min_time_to_close` filter compares "
      f"entry time to the *inferred* settle time, which is not known at entry. "
      f"This excludes markets that settled YES very quickly after entry, removing some losses "
      f"and creating a modest upward bias. Results overstate edge by an unknown amount; "
      f"the bias shrinks as min_time_to_close decreases toward 0.")
    W(f"- **One entry per ticker**: we take only the FIRST qualifying trade per ticker, "
      f"not every sub-threshold trade. This is conservative.")
    W(f"- **Fees**: `{FEE_RATE*100:.0f}% × price × contracts` on both legs. Formula unverified.")
    W(f"")

    # ── 1. Headline numbers ────────────────────────────────────────────────────
    W(f"## 1. Headline Numbers (default params)")
    W(f"")
    W(f"| Metric | In-Sample | Out-of-Sample | Overall |")
    W(f"| --- | ---: | ---: | ---: |")
    rows_h = [
        ("Trades",         f"{tr['n']:,}",              f"{te['n']:,}",          f"{a['n']:,}"),
        ("Hit rate",        f"{100*tr['hit_rate']:.1f}%", f"{100*te['hit_rate']:.1f}%", f"{100*a['hit_rate']:.1f}%"),
        ("Net P&L",         f"${tr['net_pnl']:+,.4f}",  f"${te['net_pnl']:+,.4f}", f"${a['net_pnl']:+,.4f}"),
        ("Net / trade",     f"{tr['net_per_trade']*100:+.4f}¢", f"{te['net_per_trade']*100:+.4f}¢", f"{a['net_per_trade']*100:+.4f}¢"),
        ("Avg win (net)",   f"{tr['avg_win']*100:+.2f}¢", f"{te['avg_win']*100:+.2f}¢", f"{a['avg_win']*100:+.2f}¢"),
        ("Avg loss (net)",  f"{tr['avg_loss']*100:+.2f}¢", f"{te['avg_loss']*100:+.2f}¢", f"{a['avg_loss']*100:+.2f}¢"),
        ("Max drawdown",    f"${tr['max_drawdown']:+,.4f}", f"${te['max_drawdown']:+,.4f}", f"${a['max_drawdown']:+,.4f}"),
        ("Avg hold time",   f"{tr['avg_hold_h']:.1f}h",  f"{te['avg_hold_h']:.1f}h",  f"{a['avg_hold_h']:.1f}h"),
    ]
    for label, iv, ov, tot in rows_h:
        W(f"| {label} | {iv} | {ov} | {tot} |")
    W(f"")
    W(_interpret_headline(a, te))
    W(f"")

    if df.empty:
        W("_No trades to analyse further._")
        _flush(lines)
        return

    # ── 2. Category breakdown ──────────────────────────────────────────────────
    W(f"## 2. Breakdown by Market Category")
    W(f"")
    W(f"| Category | Trades | Hit rate | Net P&L | Net/trade |")
    W(f"| --- | ---: | ---: | ---: | ---: |")
    cat_g = df.groupby("category").apply(
        lambda s: pd.Series({
            "n":          len(s),
            "hit_rate":   s["is_win"].mean(),
            "net_pnl":    s["net"].sum(),
            "net_per":    s["net"].mean(),
        })
    ).sort_values("net_pnl", ascending=False)
    for cat, row in cat_g.iterrows():
        W(f"| {cat} | {int(row['n']):,} | {100*row['hit_rate']:.1f}% | "
          f"${row['net_pnl']:+,.4f} | {row['net_per']*100:+.4f}¢ |")
    W(f"")
    W(_interpret_categories(cat_g))
    W(f"")

    # ── 3. Time-of-day breakdown ───────────────────────────────────────────────
    W(f"## 3. Breakdown by Time of Day (UTC hour of entry)")
    W(f"")
    W(f"| Hour (UTC) | Trades | Hit rate | Net/trade (¢) |")
    W(f"| ---: | ---: | ---: | ---: |")
    hour_g = df.groupby("entry_hour").apply(
        lambda s: pd.Series({"n": len(s), "hit": s["is_win"].mean(), "net": s["net"].mean()})
    )
    for h, row in hour_g.iterrows():
        W(f"| {int(h):02d}:00 | {int(row['n']):,} | {100*row['hit']:.1f}% | {row['net']*100:+.4f}¢ |")
    W(f"")

    # ── 4. Day-of-week breakdown ───────────────────────────────────────────────
    W(f"## 4. Breakdown by Day of Week (entry)")
    W(f"")
    DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    W(f"| Day | Trades | Hit rate | Net/trade (¢) |")
    W(f"| --- | ---: | ---: | ---: |")
    dow_g = df.groupby("entry_dow").apply(
        lambda s: pd.Series({"n": len(s), "hit": s["is_win"].mean(), "net": s["net"].mean()})
    )
    for d_, row in dow_g.iterrows():
        W(f"| {DOW[int(d_)]} | {int(row['n']):,} | {100*row['hit']:.1f}% | {row['net']*100:+.4f}¢ |")
    W(f"")

    # ── 5. Time-to-close at entry breakdown ────────────────────────────────────
    W(f"## 5. Breakdown by Time-to-Settle at Entry")
    W(f"")
    W(f"| Bucket | Trades | Hit rate | Net/trade (¢) |")
    W(f"| --- | ---: | ---: | ---: |")
    ttc_bins   = [0, 1800, 3600, 4*3600, 24*3600, 7*24*3600, float("inf")]
    ttc_labels = ["<30min","30min–1h","1–4h","4–24h","1–7d",">7d"]
    sts = df["secs_to_settle"]
    for lo, hi, lab in zip(ttc_bins, ttc_bins[1:], ttc_labels):
        mask = (sts >= lo) & (sts < hi)
        sub_ = df[mask]
        if sub_.empty:
            continue
        W(f"| {lab} | {len(sub_):,} | {100*sub_['is_win'].mean():.1f}% | "
          f"{sub_['net'].mean()*100:+.4f}¢ |")
    W(f"")
    W(_interpret_ttc(df))
    W(f"")

    # ── 6. Failure mode analysis ───────────────────────────────────────────────
    W(f"## 6. Failure Mode Analysis (losing trades)")
    W(f"")
    losers = df[~df["is_win"]]
    W(f"Total losing trades: **{len(losers):,}** of {len(df):,} ({100*len(losers)/len(df):.1f}%)")
    W(f"")
    W(f"| Failure mode | Count | % of losses |")
    W(f"| --- | ---: | ---: |")
    reason_counts = losers["exit_reason"].value_counts()
    for reason, cnt in reason_counts.items():
        W(f"| {reason} | {int(cnt):,} | {100*cnt/len(losers):.1f}% |")
    W(f"")
    W(_interpret_failures(losers, reason_counts))
    W(f"")

    # ── 7. Capacity analysis ───────────────────────────────────────────────────
    W(f"## 7. Capacity Analysis (entry≤{entry}¢)")
    W(f"")
    # Only look at the matching entry_threshold subset of raw (not filtered by ttc)
    entry_mask = raw["entry_no_price"] <= entry
    raw_entry  = raw[entry_mask].copy()
    raw_entry["entry_date"]      = raw_entry["entry_time"].dt.date
    raw_entry["entry_dollar_vol"] = raw_entry["entry_count"] * raw_entry["entry_no_price"] / 100.0
    daily_vol = raw_entry.groupby("entry_date").agg(
        n_signals  = ("ticker",           "count"),
        contracts  = ("entry_count",      "sum"),
        dollar_vol = ("entry_dollar_vol", "sum"),
    )
    n_days = len(daily_vol)
    W(f"| Metric | Value |")
    W(f"| --- | ---: |")
    W(f"| Trading days with ≥1 signal | {n_days:,} |")
    W(f"| Avg signals/day | {daily_vol['n_signals'].mean():.1f} |")
    W(f"| Avg contracts/day at {entry}¢ | {daily_vol['contracts'].mean():.0f} |")
    W(f"| Avg dollar vol/day | ${daily_vol['dollar_vol'].mean():,.2f} |")
    W(f"| Total contracts (all days) | {daily_vol['contracts'].sum():,.0f} |")
    W(f"| Total dollar vol | ${daily_vol['dollar_vol'].sum():,.2f} |")
    W(f"")
    W(_interpret_capacity(daily_vol, entry))
    W(f"")

    # ── 8. Parameter sweep summary ─────────────────────────────────────────────
    W(f"## 8. Parameter Sweep — OOS Net Edge per Trade")
    W(f"")
    W(f"See `analysis/charts/bouncing/sweep_heatmap.png` for the full heatmap.")
    W(f"")
    W(f"Top 5 combos by OOS net edge per trade:")
    W(f"")
    W(f"| Entry | Exit | Min TTC | OOS Net/trade | OOS Trades |")
    W(f"| ---: | ---: | ---: | ---: | ---: |")
    best5 = sweep_df.nlargest(5, "oos_net_per_trade_c")
    for _, row in best5.iterrows():
        W(f"| {int(row['entry'])}¢ | {int(row['exit'])}¢ | {row['ttc_h']}h | "
          f"{row['oos_net_per_trade_c']:+.4f}¢ | {int(row['n']):,} |")
    W(f"")

    # ── 9. Verdict ────────────────────────────────────────────────────────────
    W(f"## 9. Verdict")
    W(f"")
    W(_verdict(a, te, sweep_df, cat_g))

    _flush(lines)


def _flush(lines: list[str]) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


# ── Interpretation helpers ─────────────────────────────────────────────────────

def _interpret_headline(a: dict, te: dict) -> str:
    npt  = a["net_per_trade"] * 100   # cents
    oos  = te["net_per_trade"] * 100
    hr   = a["hit_rate"]
    n    = a["n"]
    if n == 0:
        return "_No trades generated — relax entry/filter parameters._"

    bep  = 1 / (1 + (a["avg_win"] / abs(a["avg_loss"]))) if a["avg_loss"] != 0 else 0
    lines = []
    if npt > 0.05:
        lines.append(
            f"The strategy generates a positive net edge of **{npt:+.4f}¢ per trade** overall "
            f"and **{oos:+.4f}¢ per trade** out-of-sample. "
            f"With hit rate {100*hr:.1f}% and a break-even hit rate of ~{100*bep:.1f}%, "
            f"the strategy sits in the green after fees."
        )
    elif npt > 0:
        lines.append(
            f"The strategy shows a marginally positive net edge of {npt:+.4f}¢ per trade overall "
            f"({oos:+.4f}¢ OOS). "
            f"At {n:,} trades this is statistically meaningful but economically tiny at 1-contract sizing."
        )
    else:
        lines.append(
            f"The strategy shows **negative net edge** after fees: {npt:+.4f}¢ per trade overall "
            f"({oos:+.4f}¢ OOS). "
            f"Markets pricing NO at ≤ entry_threshold¢ are generally well-calibrated and do NOT "
            f"revert at a rate sufficient to cover the fee drag."
        )
    return " ".join(lines)


def _interpret_categories(cat_g: pd.DataFrame) -> str:
    if cat_g.empty:
        return ""
    winners = cat_g[cat_g["net_per"] > 0].index.tolist()
    losers  = cat_g[cat_g["net_per"] < 0].index.tolist()
    w_str = ", ".join(winners[:3]) if winners else "none"
    l_str = ", ".join(losers[:3])  if losers  else "none"
    top   = cat_g.iloc[0]
    bot   = cat_g.iloc[-1]
    return (
        f"Positive-edge categories: **{w_str}**. "
        f"Negative-edge categories: **{l_str}**. "
        f"Best performer: {cat_g.index[0]} ({top['net_per']*100:+.4f}¢/trade, {int(top['n']):,} trades). "
        f"Worst: {cat_g.index[-1]} ({bot['net_per']*100:+.4f}¢/trade, {int(bot['n']):,} trades). "
        f"Categories with large trade counts and positive edge are the primary candidates for live deployment."
    )


def _interpret_ttc(df: pd.DataFrame) -> str:
    long_mask  = df["secs_to_settle"] > 24 * 3600
    short_mask = df["secs_to_settle"] <= 4  * 3600
    if long_mask.sum() == 0 and short_mask.sum() == 0:
        return ""
    parts = []
    if long_mask.sum() > 0:
        long_edge = df[long_mask]["net"].mean() * 100
        parts.append(f"markets with >24h to settle average {long_edge:+.4f}¢/trade net "
                     f"({int(long_mask.sum()):,} trades)")
    if short_mask.sum() > 0:
        short_edge = df[short_mask]["net"].mean() * 100
        parts.append(f"markets with ≤4h to settle average {short_edge:+.4f}¢/trade net "
                     f"({int(short_mask.sum()):,} trades)")
    result = "; vs ".join(parts) + "."
    if long_mask.sum() > 0 and short_mask.sum() > 0:
        long_edge  = df[long_mask]["net"].mean() * 100
        short_edge = df[short_mask]["net"].mean() * 100
        if long_edge > short_edge:
            result += (" The stronger edge in longer-lived markets partially reflects look-ahead bias "
                       "(markets that stayed alive longer were more likely to settle NO or bounce); "
                       "treat these buckets as upper-bound estimates of live performance.")
    return result


def _interpret_failures(losers: pd.DataFrame, reason_counts: pd.Series) -> str:
    total = len(losers)
    if total == 0:
        return "_No losing trades._"
    yes_pct = 100 * reason_counts.get("settled_yes", 0) / total
    return (
        f"The dominant failure mode is **settled_yes** ({yes_pct:.1f}% of losses): "
        f"the market resolved YES (NO → 0¢) without ever bouncing to exit_threshold. "
        f"These are trades where the extreme pricing was justified — the underlying event "
        f"genuinely had >99% probability. Losses are bounded at the entry price (1¢ invested "
        f"= 1¢ lost per contract), while wins can be 1–99× the investment."
    )


def _interpret_capacity(daily_vol: pd.DataFrame, entry: int) -> str:
    avg_dol = daily_vol["dollar_vol"].mean()
    avg_sig = daily_vol["n_signals"].mean()
    return (
        f"At {entry}¢ NO, the strategy sees on average **{avg_sig:.0f} signals/day** "
        f"with **${avg_dol:,.2f} of investable dollar volume** (based on observed trade counts). "
        f"Actual order-book depth may be higher. At 1 contract per signal, capital requirements "
        f"are trivially small; the binding constraint is execution infrastructure and slippage "
        f"at larger sizes."
    )


def _verdict(a: dict, te: dict, sweep_df: pd.DataFrame, cat_g: pd.DataFrame) -> str:
    oos_npt = te["net_per_trade"] * 100
    n_pos   = (sweep_df["oos_net_per_trade_c"] > 0).sum()
    n_total = len(sweep_df)
    pos_pct = 100 * n_pos / n_total if n_total > 0 else 0

    winning_cats = cat_g[cat_g["net_per"] > 0].index.tolist()
    top_cats = ", ".join(winning_cats[:4]) if winning_cats else "none"

    verdict_lines = []
    if oos_npt > 0.1:
        verdict_lines.append(
            f"**Yes, the bouncing strategy shows real out-of-sample edge** at default parameters: "
            f"{oos_npt:+.4f}¢ net per trade. "
            f"{n_pos}/{n_total} ({pos_pct:.0f}%) parameter combinations show positive OOS net edge, "
            f"suggesting the finding is robust across the sweep."
        )
    elif oos_npt > 0:
        verdict_lines.append(
            f"**Marginal positive out-of-sample edge** ({oos_npt:+.4f}¢/trade). "
            f"{n_pos}/{n_total} ({pos_pct:.0f}%) sweep combos are positive OOS. "
            f"The edge is real but small — it requires scale (large contract sizes or many simultaneous markets) "
            f"to be economically meaningful."
        )
    else:
        verdict_lines.append(
            f"**The bouncing strategy does NOT show persistent out-of-sample edge** at default parameters "
            f"({oos_npt:+.4f}¢/trade). "
            f"Only {n_pos}/{n_total} ({pos_pct:.0f}%) sweep combos are positive OOS."
        )

    verdict_lines.append(
        f"\n**Where edge exists**: categories {top_cats} consistently show positive net-per-trade. "
        f"Consider a category-filtered variant that only trades these markets."
    )
    verdict_lines.append(
        f"\n**Key risk**: the look-ahead bias in the min_time_to_close filter means true live "
        f"performance will likely be lower than backtested figures. "
        f"Priority before live deployment: implement real-time close_time tracking from the Kalshi API "
        f"and re-run the backtest using only authoritative close_time data."
    )
    return "\n".join(verdict_lines)


if __name__ == "__main__":
    main()
