"""Broker interface every adapter implements."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class Position:
    symbol: str
    qty: float
    avg_price: float


@dataclass
class OrderResult:
    symbol: str
    side: str  # "buy" or "sell"
    qty: float
    price: float  # fill price if known, else the quote used to size the order
    order_id: str
    status: str


class Broker(ABC):
    """Minimal surface the engine needs. Keep adapters thin."""

    name = "base"

    @abstractmethod
    def get_price(self, symbol: str) -> float:
        """Latest tradable price (mid or last)."""

    @abstractmethod
    def get_cash(self) -> float:
        """Buying power available for new positions."""

    @abstractmethod
    def get_positions(self) -> dict[str, Position]:
        """Open positions keyed by symbol."""

    @abstractmethod
    def market_order(self, symbol: str, side: str, qty: float) -> OrderResult:
        """Submit a market order."""

    def get_history(self, symbol: str, limit: int) -> list[float]:
        """Recent closing prices, oldest first. Optional: return [] if the
        broker has no historical data and the engine will build it from polls."""
        return []

    def equity(self) -> float:
        total = self.get_cash()
        for pos in self.get_positions().values():
            total += pos.qty * self.get_price(pos.symbol)
        return total
