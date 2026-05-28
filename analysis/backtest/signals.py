"""Core data structures: Signal, Position, Exit, CompletedTrade."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Signal:
    """Intent to enter a position."""
    ticker: str
    direction: str          # 'yes' | 'no'
    signal_time: datetime
    signal_price_cents: int  # cents paid per contract (entry cost)
    contracts: float
    category: str = ""       # series category for reporting
    metadata: dict = field(default_factory=dict)


@dataclass
class Position:
    """An open (or recently closed) position."""
    position_id: str
    ticker: str
    direction: str
    entry_time: datetime
    entry_price_cents: int
    contracts: float
    category: str = ""
    metadata: dict = field(default_factory=dict)


@dataclass
class Exit:
    """Signal to close a position."""
    exit_time: datetime
    exit_price_cents: int  # 100 if won outright, 0 if lost, or mid-market if early close
    reason: str            # 'settlement' | 'stop_loss' | 'take_profit' | 'signal' | 'expired'


@dataclass
class CompletedTrade:
    """One fully resolved round-trip."""
    position: Position
    exit: Exit
    gross_pnl_dollars: float
    fees_dollars: float
    net_pnl_dollars: float
    holding_seconds: int
    is_winner: bool
    is_train: bool          # True = in-sample; False = out-of-sample
