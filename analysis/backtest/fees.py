"""
Kalshi fee computation.

Kalshi's published general trading-fee formula is:

    fee = roundup_to_cent( 0.07 × C × P × (1 − P) )

where C = number of contracts in the order and P = price in dollars (0–1).
The fee is charged **per trade** (when you buy or sell into the book). It is
**NOT** charged at settlement — holding a contract to expiry incurs no exit fee.

Two consequences the previous model got wrong:
  1. Fee is proportional to P·(1−P), which → 0 at the price extremes. The old
     model used 0.07 × P, overstating fees ~7× at 95¢ and ~100× at 1¢/99¢.
  2. Settlement is free. The old model charged a fee on the settlement leg.

Both errors inflated costs precisely where the strategies operate (1¢ NO entries,
90–99¢ convergence entries), making genuinely profitable ideas look like losers.

Rounding:
  Kalshi rounds each order's fee UP to the next cent. For a 1-contract order this
  rounding dominates (min ~1¢/order). For larger orders it amortizes toward the
  smooth per-contract value 0.07·P·(1−P). `round_up=True` models the real
  per-order charge; `round_up=False` gives the at-scale per-contract edge, which
  is the cleaner lens for deciding whether a strategy has fundamental edge.

  ✅ Rate/structure still worth confirming against live statements:
     https://kalshi.com/docs/getting-started/fees
"""
from __future__ import annotations

import math

FEE_RATE = 0.07  # 7% — general markets (some series use 0.035; not modeled here)


def trade_fee(price_cents: float, contracts: float, round_up: bool = True) -> float:
    """
    Fee in dollars for a single trade leg (buy or sell into the book).

    Args:
        price_cents: Fill price in cents (0–100).
        contracts:   Number of contracts in the order.
        round_up:    If True, round the order fee up to the next cent (real Kalshi
                     behavior). If False, return the smooth per-contract value
                     (use for at-scale edge estimation).
    """
    p = max(0.0, min(1.0, price_cents / 100.0))
    raw = FEE_RATE * contracts * p * (1.0 - p)  # dollars
    if raw <= 0:
        return 0.0
    if round_up:
        return math.ceil(raw * 100.0) / 100.0
    return raw


def is_settlement_reason(reason: str) -> bool:
    """True when the exit was a hold-to-expiry settlement (no exit fee)."""
    r = (reason or "").lower()
    return r.startswith("settle") or "settlement" in r


def round_trip_fees(
    entry_price_cents: float,
    exit_price_cents: float,
    contracts: float,
    exit_is_settlement: bool = False,
    round_up: bool = True,
) -> float:
    """
    Total fees for a round trip.

    Always charges the entry trade. Charges the exit trade ONLY if the position
    was closed by selling into the book (not held to settlement).
    """
    fee = trade_fee(entry_price_cents, contracts, round_up)
    if not exit_is_settlement:
        fee += trade_fee(exit_price_cents, contracts, round_up)
    return fee
