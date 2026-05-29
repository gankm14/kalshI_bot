"""BacktestResult: metrics, markdown report, and matplotlib charts."""
from __future__ import annotations

import textwrap
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

from .signals import CompletedTrade


class BacktestResult:
    """
    Aggregates a list of CompletedTrade objects and exposes:
      - scalar summary metrics
      - render_markdown() → str (also writes file if path given)
      - render_charts(output_dir) → saves PNG files, returns list of paths
    """

    def __init__(
        self,
        trades: list[CompletedTrade],
        strategy_name: str,
        train_end_date: Optional[date],
        start_date: date,
        end_date: date,
        n_signals: int = 0,
        n_unsettled: int = 0,
        fee_note: str = "",
    ):
        self.trades = trades
        self.strategy_name = strategy_name
        self.train_end_date = train_end_date
        self.start_date = start_date
        self.end_date = end_date
        self.n_signals = n_signals
        self.n_unsettled = n_unsettled
        self.fee_note = fee_note
        self._df = self._build_df()

    # ── Private helpers ────────────────────────────────────────────────────────

    def _build_df(self) -> pd.DataFrame:
        if not self.trades:
            return pd.DataFrame()
        rows = []
        for t in self.trades:
            rows.append({
                "ticker":        t.position.ticker,
                "category":      t.position.category,
                "direction":     t.position.direction,
                "entry_time":    t.position.entry_time,
                "exit_time":     t.exit.exit_time,
                "entry_price":   t.position.entry_price_cents,
                "exit_price":    t.exit.exit_price_cents,
                "contracts":     t.position.contracts,
                "gross_pnl":     t.gross_pnl_dollars,
                "fees":          t.fees_dollars,
                "net_pnl":       t.net_pnl_dollars,
                "holding_s":     t.holding_seconds,
                "is_winner":     t.is_winner,
                "is_train":      t.is_train,
                "exit_reason":   t.exit.reason,
            })
        df = pd.DataFrame(rows)
        df["exit_time"] = pd.to_datetime(df["exit_time"])
        df["entry_time"] = pd.to_datetime(df["entry_time"])
        df.sort_values("exit_time", inplace=True)
        df.reset_index(drop=True, inplace=True)
        return df

    def _equity_curve(self, mask=None) -> pd.Series:
        if self._df.empty:
            return pd.Series(dtype=float)
        df = self._df if mask is None else self._df[mask]
        if df.empty:
            return pd.Series(dtype=float)
        curve = df.set_index("exit_time")["net_pnl"].cumsum()
        return curve

    def _max_drawdown(self, curve: pd.Series) -> float:
        if curve.empty:
            return 0.0
        peak = curve.cummax()
        return float((curve - peak).min())

    def _metrics(self, mask=None) -> dict:
        if self._df.empty:
            return self._empty_metrics()
        df = self._df if mask is None else self._df[mask]
        if df.empty:
            return self._empty_metrics()
        n = len(df)
        winners = df["is_winner"].sum()
        curve = df.set_index("exit_time")["net_pnl"].cumsum()
        return {
            "n":              n,
            "winners":        int(winners),
            "hit_rate":       winners / n,
            "gross_pnl":      float(df["gross_pnl"].sum()),
            "total_fees":     float(df["fees"].sum()),
            "net_pnl":        float(df["net_pnl"].sum()),
            "avg_win":        float(df.loc[df["is_winner"], "net_pnl"].mean()) if winners > 0 else 0.0,
            "avg_loss":       float(df.loc[~df["is_winner"], "net_pnl"].mean()) if (n - winners) > 0 else 0.0,
            "max_drawdown":   self._max_drawdown(curve),
            "avg_hold_h":     float(df["holding_s"].mean()) / 3600,
            "med_hold_h":     float(df["holding_s"].median()) / 3600,
        }

    @staticmethod
    def _empty_metrics() -> dict:
        return {k: 0 for k in [
            "n", "winners", "hit_rate", "gross_pnl", "total_fees", "net_pnl",
            "avg_win", "avg_loss", "max_drawdown", "avg_hold_h", "med_hold_h",
        ]}

    # ── Public metrics ─────────────────────────────────────────────────────────

    @property
    def total_trades(self) -> int:
        return len(self.trades)

    @property
    def hit_rate(self) -> float:
        if not self.trades:
            return 0.0
        return sum(1 for t in self.trades if t.is_winner) / len(self.trades)

    @property
    def gross_pnl(self) -> float:
        return sum(t.gross_pnl_dollars for t in self.trades)

    @property
    def net_pnl(self) -> float:
        return sum(t.net_pnl_dollars for t in self.trades)

    @property
    def total_fees(self) -> float:
        return sum(t.fees_dollars for t in self.trades)

    @property
    def max_drawdown(self) -> float:
        return self._max_drawdown(self._equity_curve())

    # ── Rendering ──────────────────────────────────────────────────────────────

    def render_markdown(self, path: Optional[Path] = None) -> str:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

        train_mask = self._df["is_train"] if not self._df.empty else None
        test_mask  = ~self._df["is_train"] if not self._df.empty else None

        m_all   = self._metrics()
        m_train = self._metrics(mask=train_mask) if train_mask is not None else self._empty_metrics()
        m_test  = self._metrics(mask=test_mask)  if test_mask  is not None else self._empty_metrics()

        def pct(x): return f"{100*x:.1f}%"
        def dlr(x): return f"${x:+,.2f}"
        def hrs(x): return f"{x:.1f}h"
        def n(x):   return f"{int(x):,}"

        lines: list[str] = []
        A = lines.append

        A(f"# Backtest Report: {self.strategy_name}")
        A(f"")
        A(f"_Generated: {now}_  ")
        A(f"_Data window: {self.start_date} → {self.end_date}_  ")
        if self.train_end_date:
            A(f"_Train/test split: train ≤ {self.train_end_date} | test > {self.train_end_date}_")
        A("")

        # ── Data coverage note ─────────────────────────────────────────────────
        A("## Data Coverage")
        A("")
        if self.n_signals >= 10_000:
            A(f"Settlement inferred from price convergence in the trades table "
              f"(final yes_price ≤ 2¢ → NO, ≥ 98¢ → YES, with ≥ 1h inactivity). "
              f"**{self.n_signals:,}** tickers matched; **{self.n_unsettled}** had no exit.")
        else:
            A(f"Settlement sourced from the markets metadata table "
              f"({now[:10]}). **{self.n_signals}** signals generated; "
              f"**{self.n_unsettled}** excluded due to missing settlement data. "
              f"For a larger sample, run `scripts/pull_markets.py --settled-pages 500`.")
        A("")

        # ── Summary table ──────────────────────────────────────────────────────
        A("## Summary")
        A("")
        A("| Metric | In-Sample | Out-of-Sample | Overall |")
        A("| --- | ---: | ---: | ---: |")

        rows_summary = [
            ("Completed trades",  n(m_train["n"]),       n(m_test["n"]),       n(m_all["n"])),
            ("Hit rate",          pct(m_train["hit_rate"]), pct(m_test["hit_rate"]), pct(m_all["hit_rate"])),
            ("Gross P&L",         dlr(m_train["gross_pnl"]), dlr(m_test["gross_pnl"]), dlr(m_all["gross_pnl"])),
            ("Total fees",        dlr(m_train["total_fees"]), dlr(m_test["total_fees"]), dlr(m_all["total_fees"])),
            ("Net P&L",           dlr(m_train["net_pnl"]), dlr(m_test["net_pnl"]), dlr(m_all["net_pnl"])),
            ("Avg win (net)",     dlr(m_train["avg_win"]), dlr(m_test["avg_win"]), dlr(m_all["avg_win"])),
            ("Avg loss (net)",    dlr(m_train["avg_loss"]), dlr(m_test["avg_loss"]), dlr(m_all["avg_loss"])),
            ("Max drawdown",      dlr(m_train["max_drawdown"]), dlr(m_test["max_drawdown"]), dlr(m_all["max_drawdown"])),
            ("Avg hold time",     hrs(m_train["avg_hold_h"]), hrs(m_test["avg_hold_h"]), hrs(m_all["avg_hold_h"])),
            ("Median hold time",  hrs(m_train["med_hold_h"]), hrs(m_test["med_hold_h"]), hrs(m_all["med_hold_h"])),
        ]
        for label, iv, ov, tot in rows_summary:
            A(f"| {label} | {iv} | {ov} | {tot} |")
        A("")

        # ── P&L by category ───────────────────────────────────────────────────
        if not self._df.empty:
            A("## P&L by Market Category")
            A("")
            A("| Category | Trades | Hit rate | Net P&L | Avg net/trade |")
            A("| --- | ---: | ---: | ---: | ---: |")
            cat_grp = self._df.groupby("category").agg(
                n=("net_pnl", "count"),
                hit=("is_winner", "mean"),
                net=("net_pnl", "sum"),
                avg=("net_pnl", "mean"),
            ).sort_values("net", ascending=False)
            for cat, row in cat_grp.iterrows():
                A(f"| {cat} | {int(row['n']):,} | {100*row['hit']:.1f}% | "
                  f"${row['net']:+,.2f} | ${row['avg']:+,.2f} |")
            A("")

        # ── Holding time distribution ─────────────────────────────────────────
        if not self._df.empty:
            A("## Holding Time Distribution")
            A("")
            ht = self._df["holding_s"] / 3600
            bins = [0, 0.25, 0.5, 1, 2, 4, 8, 24, 72, float("inf")]
            labels = ["<15min","15–30min","30min–1h","1–2h","2–4h","4–8h","8–24h","1–3d",">3d"]
            A("| Bucket | Count | % of trades |")
            A("| --- | ---: | ---: |")
            n_total = len(ht)
            for lo, hi, lab in zip(bins, bins[1:], labels):
                cnt = int(((ht >= lo) & (ht < hi)).sum())
                A(f"| {lab} | {cnt:,} | {100*cnt/n_total:.1f}% |")
            A("")

        # ── Fee note ──────────────────────────────────────────────────────────
        A("## Fee Assumptions")
        A("")
        A("⚠️  **Fee formula not verified against Kalshi statements.**")
        A("")
        A("Current formula: `fee = 0.07 × (price_cents / 100) × contracts`")
        A("Applied on both entry fill and settlement fill (0¢ settlement = 0 fee).")
        if self.fee_note:
            A(f"  \n{self.fee_note}")
        A("")
        A("_Verify at https://kalshi.com/fees before relying on these numbers._")

        text = "\n".join(lines)
        if path:
            Path(path).write_text(text, encoding="utf-8")
        return text

    def render_charts(self, output_dir: Path) -> list[Path]:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        saved: list[Path] = []

        if self._df.empty:
            return saved

        # ── Equity curve ──────────────────────────────────────────────────────
        fig, ax = plt.subplots(figsize=(11, 5))
        for label, mask, color in [
            ("In-sample",     self._df["is_train"],  "#2563eb"),
            ("Out-of-sample", ~self._df["is_train"], "#dc2626"),
        ]:
            sub = self._df[mask].copy()
            if sub.empty:
                continue
            curve = sub.sort_values("exit_time")["net_pnl"].cumsum()
            ax.plot(sub.sort_values("exit_time")["exit_time"], curve,
                    label=label, color=color, linewidth=2)

        ax.axhline(0, color="#374151", linewidth=0.8, linestyle="--")
        ax.set_xlabel("Date (exit time)")
        ax.set_ylabel("Cumulative net P&L ($)")
        ax.set_title(f"Equity Curve — {self.strategy_name}")
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"${x:,.0f}"))
        ax.legend()
        ax.grid(alpha=0.3)
        fig.tight_layout()
        p = output_dir / "equity_curve.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        saved.append(p)

        # ── Holding time histogram ─────────────────────────────────────────────
        fig, ax = plt.subplots(figsize=(9, 5))
        ht_h = self._df["holding_s"] / 3600
        bins = np.logspace(np.log10(max(ht_h.min(), 0.001)), np.log10(ht_h.max() + 0.001), 40)
        ax.hist(ht_h, bins=bins, color="#2563eb", alpha=0.8, edgecolor="none")
        ax.set_xscale("log")
        ax.set_xlabel("Holding time (hours, log scale)")
        ax.set_ylabel("Number of trades")
        ax.set_title(f"Holding Time Distribution — {self.strategy_name}")
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        p = output_dir / "holding_time_hist.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        saved.append(p)

        # ── P&L by category ───────────────────────────────────────────────────
        cat_net = self._df.groupby("category")["net_pnl"].sum().sort_values()
        if len(cat_net) > 1:
            fig, ax = plt.subplots(figsize=(max(7, len(cat_net) * 0.8), 5))
            colors = ["#dc2626" if v < 0 else "#16a34a" for v in cat_net.values]
            ax.barh(cat_net.index, cat_net.values, color=colors, alpha=0.85)
            ax.axvline(0, color="#374151", linewidth=0.8)
            ax.set_xlabel("Net P&L ($)")
            ax.set_title(f"Net P&L by Category — {self.strategy_name}")
            ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"${x:,.0f}"))
            ax.grid(axis="x", alpha=0.3)
            fig.tight_layout()
            p = output_dir / "pnl_by_category.png"
            fig.savefig(p, dpi=150)
            plt.close(fig)
            saved.append(p)

        return saved
