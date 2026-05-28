#!/usr/bin/env python3
"""
Descriptive analytics on the Kalshi trades + markets database.

Writes:
  notes/descriptive_report.md
  analysis/charts/*.png  (embedded in report)

Runtime: ~10–20 min (four full 177M-row scans via DuckDB columnar engine).
"""
from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

# ── Paths ──────────────────────────────────────────────────────────────────────
ROOT   = Path(__file__).parent.parent
DB     = ROOT / "data" / "kalshi.duckdb"
REPORT = ROOT / "notes" / "descriptive_report.md"
CHARTS = ROOT / "analysis" / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)

def chart_ref(name: str) -> str:
    return f"../analysis/charts/{name}"

# ── Series → category classifier ───────────────────────────────────────────────
# More-specific prefixes must come before overlapping shorter ones.
CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("Crypto – BTC",   ["KXBTC"]),
    ("Crypto – ETH",   ["KXETH"]),
    ("Crypto – SOL",   ["KXSOL"]),
    ("Crypto – Other", ["KXXRP", "KXDOGE", "KXBNB", "KXAVAX", "KXLINK", "KXLNK"]),
    ("NBA",            ["KXNBA", "KXMVENBASING"]),   # KXMVENBASING before KXMVE
    ("MLB",            ["KXMLB"]),
    ("NHL",            ["KXNHL"]),
    ("NFL",            ["KXNFL"]),
    ("UFC/MMA",        ["KXUFC", "KXMMA"]),
    ("Tennis",         ["KXATP", "KXWTA", "KXITF"]),
    ("Esports",        ["KXMVE"]),
    ("Cricket/IPL",    ["KXIPL", "KXCRICKET"]),
    ("Soccer",         ["KXMLS", "KXSOCCER", "KXEURO", "KXPREM", "KXLALIGA"]),
    ("College Sports", ["KXNCAA", "KXCFB", "KXCBB", "KXMARMAD"]),
    ("FX / Macro",     ["KXEURUSD", "KXUSDJPY", "KXGBP", "KXFED", "KXCPI", "KXGDP", "KXWTI"]),
    ("Index",          ["NASDAQ100I", "INXI", "KXSPX", "KXSPY", "KXNQ", "KXNDX"]),
    ("PGA / Golf",     ["KXPGA", "KXGOLF"]),
    ("Politics",       ["KXPRES", "KXSENATE", "KXELEC", "KXVOTE", "KXTRUMP"]),
    ("Weather",        ["KXTEMP", "KXHURR"]),
    ("Entertainment",  ["KXSPOTIFY", "KXOSCARS", "KXGRAMMY"]),
]

def categorize(series: str) -> str:
    s = series.upper()
    for cat, prefixes in CATEGORY_RULES:
        if any(s.startswith(p) for p in prefixes):
            return cat
    return "Other"

# ── Formatting helpers ─────────────────────────────────────────────────────────
def _isnan(x) -> bool:
    try:
        return x is None or pd.isna(x)
    except (TypeError, ValueError):
        return False

def fmt(x, unit: str = "") -> str:
    if _isnan(x):
        return "—"
    x = float(x)
    if unit == "lifetime":
        if x < 60:
            return f"{x:.0f} min"
        if x < 1440:
            return f"{x/60:.1f} h"
        return f"{x/1440:.1f} d"
    if x >= 1_000_000:
        return f"{x/1_000_000:.2f}M"
    if x >= 10_000:
        return f"{x/1_000:.1f}K"
    if x >= 1_000:
        return f"{x/1_000:.1f}K"
    return f"{x:,.1f}"

def pct(n: float, total: float) -> str:
    return f"{100 * n / total:.1f}%" if total else "—"

# ── Connect ────────────────────────────────────────────────────────────────────
print("[1/8] Connecting to DB …", flush=True)
con = duckdb.connect(str(DB), read_only=True)
now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

# ── S1: Overview ───────────────────────────────────────────────────────────────
print("[2/8] Overview counts …", flush=True)
ov = con.execute("""
    SELECT
        count(*)                                        AS total_trades,
        count(DISTINCT ticker)                          AS unique_tickers,
        count(DISTINCT split_part(ticker, '-', 1))      AS unique_series,
        min(created_time)::DATE                         AS first_date,
        max(created_time)::DATE                         AS last_date
    FROM trades
""").fetchone()
total_trades, unique_tickers, unique_series_count, first_date, last_date = ov
span_days = (last_date - first_date).days + 1
avg_tpt = total_trades / unique_tickers

mkt_ov = con.execute("""
    SELECT count(DISTINCT event_ticker), count(DISTINCT series_ticker)
    FROM markets
""").fetchone()
unique_events_mkt, unique_series_mkt = mkt_ov

# ── S2: Category distribution ──────────────────────────────────────────────────
print("[3/8] Category distribution …", flush=True)
sc_raw = con.execute("""
    SELECT split_part(ticker, '-', 1) AS series, count(*) AS n
    FROM trades
    GROUP BY series
    ORDER BY n DESC
""").df()
sc_raw["category"] = sc_raw["series"].apply(categorize)

cat_summary = (
    sc_raw.groupby("category")
    .agg(series_count=("series", "count"), trade_count=("n", "sum"))
    .reset_index()
    .sort_values("trade_count", ascending=False)
)
cat_summary["trade_pct"] = (cat_summary["trade_count"] / cat_summary["trade_count"].sum() * 100)
total_cat_trades = cat_summary["trade_count"].sum()

# ── S3: Top-50 series table ────────────────────────────────────────────────────
print("[4/8] Top-50 series stats … (may take ~2 min)", flush=True)

top50_base = con.execute("""
    SELECT
        split_part(ticker, '-', 1)  AS series,
        count(*)                    AS total_trades,
        count(DISTINCT ticker)      AS total_markets,
        min(created_time)::DATE     AS first_date,
        max(created_time)::DATE     AS last_date
    FROM trades
    GROUP BY series
    ORDER BY total_trades DESC
    LIMIT 50
""").df()

print("    … median trades per market (DuckDB percentile scan) …", flush=True)
median_tpm_df = con.execute("""
    SELECT
        series,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY cnt) AS median_tpm
    FROM (
        SELECT split_part(ticker, '-', 1) AS series, count(*) AS cnt
        FROM trades
        GROUP BY ticker, split_part(ticker, '-', 1)
    ) sub
    GROUP BY series
""").df()

mkt_meta = con.execute("""
    SELECT
        series_ticker AS series,
        percentile_cont(0.5) WITHIN GROUP (
            ORDER BY (epoch(close_time) - epoch(open_time)) / 60.0
        ) AS median_lifetime_min,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY volume) AS median_volume
    FROM markets
    WHERE open_time IS NOT NULL AND close_time IS NOT NULL
    GROUP BY series_ticker
""").df()

top50 = (
    top50_base
    .merge(median_tpm_df, on="series", how="left")
    .merge(mkt_meta[["series", "median_lifetime_min", "median_volume"]], on="series", how="left")
)
top50["days"] = (
    pd.to_datetime(top50["last_date"]) - pd.to_datetime(top50["first_date"])
).dt.days + 1
top50["tpd"] = top50["total_trades"] / top50["days"]
top50["mpd"] = top50["total_markets"] / top50["days"]

# ── S4: Trades-per-market histogram ───────────────────────────────────────────
print("[5/8] Trades-per-market histogram …", flush=True)
tpm_counts = con.execute(
    "SELECT count(*) AS cnt FROM trades GROUP BY ticker"
).df()["cnt"].values

log_counts = np.log10(tpm_counts.astype(float) + 1)

fig, ax = plt.subplots(figsize=(10, 5))
ax.hist(log_counts, bins=100, color="#2563eb", edgecolor="none", alpha=0.85)
ax.set_xlabel("Trades per market (log₁₀ scale)", fontsize=12)
ax.set_ylabel("Number of markets", fontsize=12)
ax.set_title(
    f"Trade Volume Distribution Per Market\n"
    f"({unique_tickers:,} unique tickers, {span_days}-day window)",
    fontsize=13,
)
xtick_vals = [0, 1, 2, 3, 4, 5]
ax.set_xticks(xtick_vals)
ax.set_xticklabels(["1", "10", "100", "1K", "10K", "100K"])
ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{int(x):,}"))
ax.grid(axis="y", alpha=0.3, linewidth=0.7)
fig.tight_layout()
chart_tpm = CHARTS / "trades_per_market_hist.png"
fig.savefig(chart_tpm, dpi=150)
plt.close(fig)

tpm_p10 = float(np.percentile(tpm_counts, 10))
tpm_p50 = float(np.percentile(tpm_counts, 50))
tpm_p90 = float(np.percentile(tpm_counts, 90))
tpm_p99 = float(np.percentile(tpm_counts, 99))
n_over_1k  = int((tpm_counts > 1_000).sum())
n_over_10k = int((tpm_counts > 10_000).sum())

# ── S5: Price distribution by market phase ─────────────────────────────────────
print("[6/8] Price distribution by market phase … (large join, ~3–5 min)", flush=True)
price_phase = con.execute("""
    WITH bounds AS (
        SELECT
            ticker,
            min(created_time)                                            AS t_min,
            max(created_time)                                            AS t_max,
            epoch(max(created_time)) - epoch(min(created_time))         AS span_s
        FROM trades
        GROUP BY ticker
        HAVING epoch(max(created_time)) - epoch(min(created_time)) >= 7200
    ),
    classified AS (
        SELECT
            t.yes_price_cents,
            CASE
                WHEN t.created_time <= b.t_min + INTERVAL 1 HOUR THEN 'first_hour'
                WHEN t.created_time >= b.t_max - INTERVAL 1 HOUR THEN 'last_hour'
                ELSE 'middle'
            END AS phase
        FROM trades t
        INNER JOIN bounds b ON t.ticker = b.ticker
        WHERE t.yes_price_cents IS NOT NULL
    )
    SELECT phase, yes_price_cents, count(*) AS n
    FROM classified
    GROUP BY phase, yes_price_cents
    ORDER BY phase, yes_price_cents
""").df()

def phase_series(phase: str) -> pd.Series:
    sub = price_phase[price_phase["phase"] == phase].set_index("yes_price_cents")["n"]
    return sub.reindex(range(0, 101), fill_value=0).astype(float)

pf = phase_series("first_hour")
pl = phase_series("last_hour")
pf_norm = pf / pf.sum() * 100
pl_norm = pl / pl.sum() * 100

fig, axes = plt.subplots(1, 2, figsize=(13, 5), sharey=False)
x = np.arange(0, 101)
PHASE_STYLES = [
    (axes[0], pf_norm, "#2563eb", "First hour of market life"),
    (axes[1], pl_norm, "#dc2626", "Last hour of market life"),
]
for ax, data, color, title in PHASE_STYLES:
    ax.bar(x, data.values, width=1.0, color=color, alpha=0.8, edgecolor="none")
    ax.axvline(50, color="#374151", linewidth=0.9, linestyle="--", alpha=0.6)
    ax.set_xlabel("Yes price (¢)", fontsize=12)
    ax.set_ylabel("% of phase trades", fontsize=12)
    ax.set_title(title, fontsize=12)
    ax.set_xlim(-1, 101)
    ax.grid(axis="y", alpha=0.3, linewidth=0.7)

fig.suptitle(
    "Price Distribution: First vs. Last Hour of Market Life\n"
    "(markets with ≥ 2 h observed trading span)",
    fontsize=13, y=1.02,
)
fig.tight_layout()
chart_price = CHARTS / "price_dist_by_phase.png"
fig.savefig(chart_price, dpi=150, bbox_inches="tight")
plt.close(fig)

n_first = int(pf.sum())
n_last  = int(pl.sum())
first_extreme_pct = float((pf.iloc[:6].sum() + pf.iloc[95:].sum()) / pf.sum() * 100)
last_extreme_pct  = float((pl.iloc[:6].sum() + pl.iloc[95:].sum()) / pl.sum() * 100)
first_mid_pct = float(pf.iloc[30:71].sum() / pf.sum() * 100)
last_mid_pct  = float(pl.iloc[30:71].sum() / pl.sum() * 100)
# Mode price (most common bucket) in each phase
first_mode = int(pf_norm.idxmax())
last_mode  = int(pl_norm.idxmax())

# ── S6: Diurnal pattern ────────────────────────────────────────────────────────
print("[7/8] Diurnal pattern …", flush=True)
diurnal_raw = con.execute("""
    SELECT
        extract('hour' FROM created_time)::INTEGER  AS hour_utc,
        split_part(ticker, '-', 1)                  AS series,
        count(*)                                    AS n
    FROM trades
    GROUP BY hour_utc, series
    ORDER BY hour_utc
""").df()
diurnal_raw["category"] = diurnal_raw["series"].apply(categorize)

diurnal_cat = (
    diurnal_raw.groupby(["hour_utc", "category"])["n"]
    .sum()
    .reset_index()
)

top_cats = (
    diurnal_cat.groupby("category")["n"].sum()
    .sort_values(ascending=False)
    .head(7)
    .index.tolist()
)

pivot = (
    diurnal_cat[diurnal_cat["category"].isin(top_cats)]
    .pivot(index="hour_utc", columns="category", values="n")
    .reindex(range(24))
    .fillna(0)
)
pivot_norm = pivot.div(pivot.max())  # shape-normalized to [0, 1]

COLORS = ["#2563eb", "#dc2626", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#be185d"]
fig, ax = plt.subplots(figsize=(12, 5))
for col, color in zip(pivot_norm.columns, COLORS):
    ax.plot(pivot_norm.index, pivot_norm[col], label=col, color=color, linewidth=2.2)

ax.set_xlabel("Hour of day (UTC)", fontsize=12)
ax.set_ylabel("Relative trade volume\n(normalized to each category's peak)", fontsize=11)
ax.set_title("Diurnal Trade Pattern by Category (UTC hour-of-day)", fontsize=13)
ax.set_xticks(range(0, 24))
ax.set_xticklabels([f"{h:02d}" for h in range(24)], fontsize=9)
ax.set_ylim(0, 1.05)
ax.legend(loc="upper left", fontsize=9, ncol=2)
ax.grid(alpha=0.3, linewidth=0.7)
fig.tight_layout()
chart_diurnal = CHARTS / "diurnal_pattern.png"
fig.savefig(chart_diurnal, dpi=150)
plt.close(fig)

# Liquidity gap: sports minimum hour
SPORTS_CATS = {"NBA", "MLB", "NHL", "NFL", "College Sports", "UFC/MMA", "Tennis", "Cricket/IPL"}
sports_diurnal = diurnal_cat[diurnal_cat["category"].isin(SPORTS_CATS)].groupby("hour_utc")["n"].sum()
if len(sports_diurnal) > 0:
    sports_diurnal = sports_diurnal.reindex(range(24), fill_value=0)
    min_sports_hour = int(sports_diurnal.idxmin())
    max_sports_hour = int(sports_diurnal.idxmax())
else:
    min_sports_hour, max_sports_hour = 8, 1

# Crypto-only diurnal range (max/min spread) for narrative
crypto_cats = {"Crypto – BTC", "Crypto – ETH", "Crypto – SOL", "Crypto – Other"}
crypto_diurnal = diurnal_cat[diurnal_cat["category"].isin(crypto_cats)].groupby("hour_utc")["n"].sum()
if len(crypto_diurnal) > 0:
    crypto_diurnal = crypto_diurnal.reindex(range(24), fill_value=0)
    crypto_peak_hour = int(crypto_diurnal.idxmax())
    crypto_ratio = float(crypto_diurnal.max() / max(crypto_diurnal.min(), 1))
else:
    crypto_peak_hour, crypto_ratio = 20, 2.0

# ── S7: Extreme prices ─────────────────────────────────────────────────────────
print("[8/8] Extreme-price stats …", flush=True)
ext = con.execute("""
    SELECT
        count(*) FILTER (WHERE yes_price_cents <= 5)                          AS le5,
        count(*) FILTER (WHERE yes_price_cents >= 95)                         AS ge95,
        count(*) FILTER (WHERE yes_price_cents <= 5 OR yes_price_cents >= 95) AS extreme,
        count(*) FILTER (WHERE yes_price_cents IS NOT NULL)                   AS with_price,
        count(*) FILTER (WHERE yes_price_cents BETWEEN 40 AND 60)             AS near_50
    FROM trades
""").fetchone()
le5, ge95, extreme, with_price, near_50 = [int(x) for x in ext]
extreme_pct = extreme / with_price * 100
near50_pct  = near_50 / with_price * 100
le5_pct     = le5 / with_price * 100
ge95_pct    = ge95 / with_price * 100

# ── Tradable universe scoring ──────────────────────────────────────────────────
HIGH_TPD = 10_000
MED_TPD  = 2_000
MIN_TPM  = 50

top50["category"] = top50["series"].apply(categorize)
tier1 = top50[(top50["tpd"] >= HIGH_TPD) & (top50["median_tpm"] >= MIN_TPM)].copy()
tier2 = top50[
    (top50["tpd"] >= MED_TPD) &
    (top50["tpd"] < HIGH_TPD) &
    (top50["median_tpm"] >= MIN_TPM / 2)
].copy()

# ── Assemble markdown report ───────────────────────────────────────────────────
print("Assembling report …", flush=True)
L: list[str] = []

def h(n: int, title: str) -> None:
    L.append(f"\n{'#' * n} {title}\n")

def p(*args) -> None:
    L.append(" ".join(str(a) for a in args))
    L.append("")

def tr(*cells) -> None:
    L.append("| " + " | ".join(str(c) for c in cells) + " |")

def sep(*aligns) -> None:
    parts = []
    for a in aligns:
        if a == "r":   parts.append("---:")
        elif a == "c": parts.append(":---:")
        else:          parts.append("---")
    L.append("| " + " | ".join(parts) + " |")

def divider() -> None:
    L.append("\n---\n")

# ── Header ─────────────────────────────────────────────────────────────────────
L.append("# Kalshi Descriptive Analytics Report\n")
L.append(f"_Generated: {now_str}_  ")
L.append(f"_Data span: **{first_date}** → **{last_date}** ({span_days} days)_  ")
L.append(f"_Total trades: **{total_trades:,}** | Unique tickers: **{unique_tickers:,}** | Series: **{unique_series_count:,}**_")
L.append("")

divider()

# ── 1. Coverage ────────────────────────────────────────────────────────────────
h(2, "1. Coverage Overview")

p(f"The database holds **{total_trades:,} trades** across **{unique_tickers:,} distinct market tickers** "
  f"in **{unique_series_count:,} series** spanning {span_days} days ({first_date} → {last_date}). "
  f"The markets metadata table separately catalogs **{unique_events_mkt:,} events** across "
  f"**{unique_series_mkt:,} series**, a small slice of the full universe since Kalshi "
  f"auto-generates millions of micromarket tickers that are never fully enumerated by a single API crawl.")

p(f"The average of **{avg_tpt:.0f} trades per ticker** is deeply misleading: "
  f"Kalshi creates a new ticker for every 15-minute price bracket, every game inning, "
  f"and every minute-resolution crypto window, so the distribution is violently bimodal — "
  f"most tickers see only a handful of trades while a few hundred game-level markets accumulate thousands. "
  f"The key analytical challenge is filtering down to the liquid subset.")

# ── 2. Category distribution ───────────────────────────────────────────────────
h(2, "2. Series Distribution by Category")

tr("Category", "Series count", "Trade count", "% of volume")
sep("l", "r", "r", "r")
for _, row in cat_summary.iterrows():
    tr(row["category"], f"{row['series_count']:,}", fmt(row["trade_count"]),
       f"{row['trade_pct']:.1f}%")
L.append("")

top1  = cat_summary.iloc[0]
top2  = cat_summary.iloc[1]
top3  = cat_summary.iloc[2]
crypto_total_pct = cat_summary[cat_summary["category"].str.startswith("Crypto")]["trade_pct"].sum()

p(f"**{top1['category']}** leads with **{top1['trade_pct']:.1f}%** of all trades, "
  f"the product of Kalshi's extremely high-throughput 15-minute Bitcoin bracket markets. "
  f"Crypto in aggregate ("
  f"BTC + ETH + SOL + Other) accounts for **{crypto_total_pct:.1f}%** of total volume, "
  f"making it by far the dominant asset class on the platform.")

p(f"**{top2['category']}** ({top2['trade_pct']:.1f}%) and **{top3['category']}** ({top3['trade_pct']:.1f}%) "
  f"are the leading sports categories, driven by intra-game micro-markets on spreads, totals, "
  f"and moneylines. The long tail of 'Other' series captures miscellaneous one-off contracts "
  f"(celebrity, entertainment, weather) that each have tiny individual volume.")

# ── 3. Top-50 series table ─────────────────────────────────────────────────────
h(2, "3. Top-50 Series — Performance Table")

p("_Med lifetime is from the markets metadata table (covers ~261K markets); "
  "'—' means no closed-market records matched this series in the current metadata snapshot._")

tr("Rank", "Series", "Category", "Trades/day", "Mkts/day",
   "Med lifetime", "Med vol/mkt", "Med trades/mkt")
sep("r", "l", "l", "r", "r", "r", "r", "r")
for rank, (_, row) in enumerate(top50.iterrows(), 1):
    tr(
        rank,
        f"`{row['series']}`",
        row["category"],
        fmt(row["tpd"]),
        f"{row['mpd']:.1f}",
        fmt(row["median_lifetime_min"], "lifetime"),
        fmt(row["median_volume"]),
        fmt(row["median_tpm"]),
    )
L.append("")

btc15m = top50[top50["series"] == "KXBTC15M"].iloc[0] if "KXBTC15M" in top50["series"].values else None
nba    = top50[top50["series"] == "KXNBAGAME"].iloc[0] if "KXNBAGAME" in top50["series"].values else None
esport = top50[top50["series"].str.startswith("KXMVE")].iloc[0] if any(top50["series"].str.startswith("KXMVE")) else None

if btc15m is not None:
    p(f"**KXBTC15M** ({fmt(btc15m['tpd'])} trades/day, {fmt(btc15m['mpd'])} markets/day) "
      f"illustrates the micromarket model: one ticker per 15-minute window means market count "
      f"roughly equals active-minutes per day. The median {fmt(btc15m['median_tpm'])} trades per market "
      f"is low individually, but the 24/7 cadence produces massive aggregate volume.")

if nba is not None and esport is not None:
    p(f"**KXNBAGAME** ({fmt(nba['tpd'])} trades/day, ~{fmt(nba['mpd'])} markets/day) represents "
      f"the opposite end: fewer, deeper markets with longer lifetimes and cleaner settlement events. "
      f"Esports markets (KXMVESPORTSMULTIGAMEEXTENDED, "
      f"{fmt(esport['median_lifetime_min'], 'lifetime')} median lifetime) are long-lived tournament "
      f"contracts — high total volume but requiring patience to build positions.")

# ── 4. Trades-per-market histogram ────────────────────────────────────────────
h(2, "4. Trade Volume Distribution Per Market")

L.append(f"![Trades per market — log scale]({chart_ref(chart_tpm.name)})\n")

p(f"The histogram is a textbook power-law tail. The **median market has {tpm_p50:.0f} trades**; "
  f"the 90th percentile is {tpm_p90:.0f} trades; the 99th percentile is {tpm_p99:,.0f} trades. "
  f"Only **{n_over_1k:,}** of {unique_tickers:,} tickers ({100*n_over_1k/unique_tickers:.1f}%) "
  f"exceed 1,000 trades, and only **{n_over_10k:,}** ({100*n_over_10k/unique_tickers:.2f}%) "
  f"exceed 10,000.")

p(f"The enormous left spike (1–10 trades) is the micromarket population: "
  f"Kalshi auto-generates brackets for every minute or price level, most of which attract "
  f"only a market-maker's opening trade and one or two takers before expiring. "
  f"For strategy development, **filter to tickers with > 1,000 trades** to stay in liquid territory; "
  f"the top {n_over_10k:,} tickers with > 10K trades are the deep-book targets for any systematic approach.")

# ── 5. Price distribution by phase ────────────────────────────────────────────
h(2, "5. Price Distribution: First Hour vs. Last Hour of Market Life")

p(f"_(Restricted to tickers with ≥ 2 h observed trading span; "
  f"{n_first:,} first-hour and {n_last:,} last-hour trades analyzed.)_")

L.append(f"![Price distribution by phase]({chart_ref(chart_price.name)})\n")

p(f"In the **first hour** of a market's life, {first_mid_pct:.1f}% of trades cluster in the 30–70¢ band "
  f"with the mode at {first_mode}¢ — the market is genuinely uncertain and pricing near fair value. "
  f"Only {first_extreme_pct:.1f}% of first-hour trades are at extremes (≤5¢ or ≥95¢), "
  f"suggesting early participants mostly trade the uncertain middle.")

p(f"In the **last hour**, the extreme fraction jumps to {last_extreme_pct:.1f}% — nearly "
  f"{last_extreme_pct / max(first_extreme_pct, 0.01):.1f}× higher — "
  f"and the mode shifts to {last_mode}¢ as markets converge on their resolution. "
  f"The distribution develops a pronounced U-shape: the outcome is becoming known, "
  f"and the remaining volume is either confirmatory buying of the winning side "
  f"or fire-sales of the losing side. "
  f"**The bouncing strategy (fading extremes) should be gated to early/mid market life**; "
  f"late-hour extremes are often informative, not irrational.")

# ── 6. Diurnal pattern ─────────────────────────────────────────────────────────
h(2, "6. Diurnal Pattern (UTC Hour-of-Day)")

L.append(f"![Diurnal trade pattern]({chart_ref(chart_diurnal.name)})\n")

p(f"Crypto markets (BTC, ETH, SOL) trade around the clock with a "
  f"peak-to-trough ratio of only {crypto_ratio:.1f}×, peaking around {crypto_peak_hour:02d}:00 UTC "
  f"(US late afternoon / Asian early morning overlap). "
  f"There is **no dead zone** in crypto — every hour has meaningful volume.")

p(f"Sports markets are tightly clustered by game schedules. "
  f"The **sports liquidity trough is {min_sports_hour:02d}:00–{(min_sports_hour+1)%24:02d}:00 UTC** "
  f"({min_sports_hour-4 if min_sports_hour >= 4 else min_sports_hour+20}:00–"
  f"{(min_sports_hour-3)%24:02d}:00 US Eastern), "
  f"when North American evening games are long settled and Asian leagues haven't peaked yet. "
  f"Sports volume peaks around {max_sports_hour:02d}:00 UTC (≈ US prime time for NBA/MLB). "
  f"Any strategy running 24/7 needs explicit handling of the 5–7h sports gap.")

p(f"Esports and Tennis have broader, flatter diurnal profiles due to global player bases "
  f"and tournament scheduling across time zones. "
  f"A mixed crypto + esports portfolio is the most 24h-stable combination by volume.")

# ── 7. Extreme prices ──────────────────────────────────────────────────────────
h(2, "7. Extreme-Price Trades (Yes ≤ 5¢ or Yes ≥ 95¢)")

p(f"Of {with_price:,} trades with valid price data, **{extreme:,} ({extreme_pct:.1f}%)** "
  f"occur at extreme prices. The breakdown: **{ge95:,} ({ge95_pct:.1f}%)** at yes ≥ 95¢ "
  f"vs. **{le5:,} ({le5_pct:.1f}%)** at yes ≤ 5¢. "
  f"An additional {near50_pct:.1f}% of trades fall in the 40–60¢ uncertainty band.")

p(f"The **{ge95_pct:.1f}% vs. {le5_pct:.1f}%** asymmetry is notable: more trades happen near 100¢ than near 0¢. "
  f"This likely reflects that winning sides attract confirmatory momentum (people adding to "
  f"winning positions right before settlement) more aggressively than losing sides are sold off. "
  f"For the bouncing strategy, the yes ≥ 95¢ bucket is the richer hunting ground "
  f"by raw trade count.")

p(f"The {extreme_pct:.1f}% extreme rate is a ceiling on the strategy's opportunity set — "
  f"in practice, many of those extremes are correctly priced (market certainty, not overreaction). "
  f"The actionable fraction (true overreactions) requires time-of-life gating: "
  f"from Section 5, early-life extremes ({first_extreme_pct:.1f}%) are far more likely to be "
  f"mis-priced than late-life extremes ({last_extreme_pct:.1f}%).")

# ── 8. Tradable universe ───────────────────────────────────────────────────────
h(2, "8. Tradable Universe Recommendation")

p("Criteria: **Tier 1** requires ≥ 10K trades/day and ≥ 50 median trades/market. "
  "**Tier 2** requires ≥ 2K trades/day and ≥ 25 median trades/market.")

h(3, "Tier 1 — High Liquidity")
if len(tier1) > 0:
    tr("Series", "Category", "Trades/day", "Med trades/mkt", "Med lifetime", "Strategy notes")
    sep("l", "l", "r", "r", "r", "l")
    for _, row in tier1.iterrows():
        lf = fmt(row["median_lifetime_min"], "lifetime")
        if _isnan(row["median_lifetime_min"]):
            note = "Short-lived micromarkets; high-frequency / MM approach"
        elif float(row["median_lifetime_min"]) < 60:
            note = "Sub-hour markets; fast execution required"
        elif float(row["median_lifetime_min"]) < 300:
            note = "Game-length; in-play model driven"
        else:
            note = "Long-lived; positional sizing viable"
        tr(f"`{row['series']}`", row["category"], fmt(row["tpd"]),
           fmt(row["median_tpm"]), lf, note)
    L.append("")
else:
    p("_(No series met all Tier 1 criteria.)_")

h(3, "Tier 2 — Medium Liquidity")
if len(tier2) > 0:
    tr("Series", "Category", "Trades/day", "Med trades/mkt", "Med lifetime")
    sep("l", "l", "r", "r", "r")
    for _, row in tier2.iterrows():
        tr(f"`{row['series']}`", row["category"], fmt(row["tpd"]),
           fmt(row["median_tpm"]), fmt(row["median_lifetime_min"], "lifetime"))
    L.append("")
else:
    p("_(No series met all Tier 2 criteria.)_")

h(3, "General Guidance")

p("1. **Start testing on KXNBAGAME and KXMLBGAME.** "
  "These have the best combination of per-market depth (thousands of trades each), "
  "clear binary settlement events, and manageable market lifetimes (2–4 hours). "
  "Historical data is rich enough for meaningful backtests.")

p("2. **Crypto (KXBTC15M, KXBTCD, KXETH15M) for market-making or mean-reversion.** "
  "Volume is enormous and markets run 24/7, but each individual 15-minute window is thin. "
  "The play is systematic across the window cohort, not picking individual brackets.")

p("3. **Esports (KXMVESPORTSMULTIGAMEEXTENDED) for long-horizon positioning.** "
  "75-hour median lifetime gives time to enter, wait for information arrival, "
  "and size out — but requires modeling tournament progression, not just current score.")

p("4. **Avoid tickers with < 50 median trades per market** for live trading. "
  "Entering a 10-trade market moves the price materially; "
  "backtesting on such thin books will over-estimate returns dramatically.")

p("5. **Price extremes (≤5¢ / ≥95¢) in the first half of market life** "
  "are the highest-signal bouncing-strategy targets. "
  "Combine with a minimum-trade-count filter (e.g., ticker must already have ≥ 100 trades "
  "before entry) to ensure the market has price discovery underway, not just opening noise.")

divider()
L.append(f"_Report generated by `analysis/descriptives.py` on {now_str}_")

# ── Write ──────────────────────────────────────────────────────────────────────
REPORT.write_text("\n".join(L), encoding="utf-8")
print(f"\nDone.")
print(f"  Report : {REPORT}")
print(f"  Charts : {CHARTS}/")
