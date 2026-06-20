"""
Live feature engineering + scoring for the bounce classifier.

Mirrors the DuckDB feature logic in `bounce_classifier.py`, but operates on an
in-memory DataFrame of a single ticker's recent trades so the paper trader can
score a signal at fire-time. Kept deliberately small and side-effect-free.

The model is used ONLY to attach a predicted bounce probability to each paper
trade for later monitoring — never to filter signals (see
notes/bounce_ml_overlay.md: filtering does not improve total net P&L).
"""
from __future__ import annotations

import pickle
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from analysis.backtest.engine import _categorize

MODEL_PATH = Path(__file__).resolve().parent / "bounce_model.pkl"


def load_model(path: Path = MODEL_PATH) -> Optional[dict]:
    """Load the persisted model bundle, or None if it hasn't been trained yet."""
    if not Path(path).exists():
        return None
    with open(path, "rb") as fh:
        return pickle.load(fh)


def featurize_one(
    trades: pd.DataFrame,
    entry_time: datetime,
    entry_yes_cents: int,
    series_ticker: str,
    settle_time: datetime,
    first_trade_time: datetime,
) -> dict:
    """
    Build the model feature dict for one signal.

    Args:
        trades:           DataFrame of this ticker's trades with columns
                          ['created_time','yes_price_cents','count'] (UTC, tz-aware
                          or naive — coerced internally). Should cover ≥60 min before
                          entry; more is better for VWAP-since-open.
        entry_time:       Signal timestamp.
        entry_yes_cents:  YES price at entry (≈ 100 − entry NO price).
        series_ticker:    Series prefix (e.g. 'KXNBA') for category one-hot.
        settle_time:      Market close/settle time (known a priori from contract spec).
        first_trade_time: Earliest trade for this market (for market age).
    """
    t = trades.copy()
    t["created_time"] = pd.to_datetime(t["created_time"]).dt.tz_localize(None)
    et = pd.Timestamp(entry_time).tz_localize(None) if pd.Timestamp(entry_time).tzinfo \
        else pd.Timestamp(entry_time)
    t = t[t["created_time"] < et]

    def _win(mins):
        return t[t["created_time"] >= et - pd.Timedelta(minutes=mins)]

    w10, w30, w60 = _win(10), _win(30), _win(60)
    f: dict = {}

    # Time-of-day
    f["hour"] = et.hour
    f["dow"] = et.dayofweek
    f["is_weekend"] = int(et.dayofweek >= 5)

    # Log durations (strip tz so arithmetic with the naive entry time is safe)
    def _naive(ts):
        ts = pd.Timestamp(ts)
        return ts.tz_localize(None) if ts.tzinfo else ts
    sts = max(0.0, (_naive(settle_time) - et).total_seconds())
    age = max(0.0, (et - _naive(first_trade_time)).total_seconds())
    f["log_ttc"] = float(np.log1p(sts))
    f["log_market_age"] = float(np.log1p(age))

    # Rolling volume
    f["vol_10m"] = float(w10["count"].sum())
    f["vol_30m"] = float(w30["count"].sum())
    f["vol_60m"] = float(w60["count"].sum())

    # Rolling price stddev (sample); 0 if <2 points
    f["std_10m"] = float(w10["yes_price_cents"].std(ddof=1)) if len(w10) > 1 else 0.0
    f["std_30m"] = float(w30["yes_price_cents"].std(ddof=1)) if len(w30) > 1 else 0.0
    f["std_60m"] = float(w60["yes_price_cents"].std(ddof=1)) if len(w60) > 1 else 0.0

    # Momentum: % change from price W-ago to entry yes
    ey = float(entry_yes_cents)
    for mins, key in [(5, "mom_5m"), (15, "mom_15m"), (60, "mom_60m")]:
        prior = t[t["created_time"] <= et - pd.Timedelta(minutes=mins)]
        if len(prior):
            p_ago = float(prior.iloc[-1]["yes_price_cents"])
            f[key] = (ey - p_ago) / p_ago * 100.0 if p_ago > 0 else 0.0
        else:
            f[key] = 0.0

    # Volume at entry price level in prior hour (yes == entry_yes)
    f["vol_at_entry_1h"] = float(w60.loc[w60["yes_price_cents"] == entry_yes_cents, "count"].sum())

    # Distance from VWAP since open
    if t["count"].sum() > 0:
        vwap = float((t["yes_price_cents"] * t["count"]).sum() / t["count"].sum())
    else:
        vwap = ey
    f["dist_from_vwap"] = ey - vwap

    f["_category"] = _categorize(series_ticker)
    return f


def score(model_bundle: dict, feats: dict) -> float:
    """Return predicted bounce probability for one feature dict."""
    cols = model_bundle["feature_columns"]
    row = {c: 0.0 for c in cols}
    for k, v in feats.items():
        if k == "_category":
            cat_col = f"cat_{v}"
            if cat_col in row:
                row[cat_col] = 1.0
        elif k in row:
            row[k] = float(v)
    X = pd.DataFrame([row], columns=cols)
    return float(model_bundle["model"].predict_proba(X)[:, 1][0])
