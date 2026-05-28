"""
Kalshi fee computation.

⚠️  FLAGGED: Kalshi's exact fee formula is not confirmed from public docs.
    This implements: fee = FEE_RATE × (price_cents / 100) × contracts

    The 7% rate is from Kalshi's published schedule as of 2025.
    There is ambiguity about whether fee applies to each side's own price or
    to min(price, 100-price) — the two differ significantly at extreme prices.
    Current implementation uses each side's own price.

    Fee is charged on entry. At settlement, a fee is charged only if the
    position wins (receives 100¢), treating the settlement as an "exit fill".
    A losing settlement (receives 0¢) has zero fee.

    ✅ Verify before live use: https://kalshi.com/fees
"""

FEE_RATE = 0.07  # 7%


def compute_fee(price_cents: int, contracts: float) -> float:
    """
    Returns total trading fee in dollars for one trade leg.

    Args:
        price_cents: Price paid or received per contract, in cents (0–100).
        contracts:   Number of contracts.

    Returns:
        Fee in dollars (always ≥ 0).
    """
    if price_cents <= 0:
        return 0.0
    return FEE_RATE * (price_cents / 100.0) * contracts


def round_trip_fees(
    entry_price_cents: int,
    exit_price_cents: int,
    contracts: float,
) -> float:
    """Total fees for both legs of a trade."""
    return compute_fee(entry_price_cents, contracts) + compute_fee(exit_price_cents, contracts)
