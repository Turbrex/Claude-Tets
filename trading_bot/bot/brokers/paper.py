"""In-memory simulated broker used for backtests and dry runs."""
from __future__ import annotations

import itertools

from .base import Broker, OrderResult, Position


class PaperBroker(Broker):
    name = "paper"

    def __init__(self, cash: float = 10_000.0, fee_rate: float = 0.0, slippage: float = 0.0005,
                 price_source: Broker | None = None):
        """
        fee_rate: fraction of notional charged per fill (e.g. 0.001 = 0.1%).
        slippage: fraction the fill is worse than the quote, to keep results honest.
        price_source: optional real broker to pull live quotes from (dry-run mode).
        """
        self.cash = cash
        self.fee_rate = fee_rate
        self.slippage = slippage
        self.price_source = price_source
        self.positions: dict[str, Position] = {}
        self.prices: dict[str, float] = {}
        self.trades: list[OrderResult] = []
        self._ids = itertools.count(1)

    def set_price(self, symbol: str, price: float) -> None:
        self.prices[symbol] = price

    def get_price(self, symbol: str) -> float:
        if self.price_source is not None:
            self.prices[symbol] = self.price_source.get_price(symbol)
        return self.prices[symbol]

    def get_history(self, symbol: str, limit: int) -> list[float]:
        return self.price_source.get_history(symbol, limit) if self.price_source else []

    def get_cash(self) -> float:
        return self.cash

    def get_positions(self) -> dict[str, Position]:
        return dict(self.positions)

    def market_order(self, symbol: str, side: str, qty: float) -> OrderResult:
        if qty <= 0:
            raise ValueError("qty must be positive")
        quote = self.get_price(symbol)
        if side == "buy":
            fill = quote * (1 + self.slippage)
            cost = fill * qty * (1 + self.fee_rate)
            if cost > self.cash + 1e-9:
                raise ValueError(f"insufficient cash: need {cost:.2f}, have {self.cash:.2f}")
            self.cash -= cost
            pos = self.positions.get(symbol)
            if pos:
                new_qty = pos.qty + qty
                pos.avg_price = (pos.avg_price * pos.qty + fill * qty) / new_qty
                pos.qty = new_qty
            else:
                self.positions[symbol] = Position(symbol, qty, fill)
        elif side == "sell":
            pos = self.positions.get(symbol)
            if not pos or pos.qty < qty - 1e-12:
                raise ValueError(f"cannot sell {qty} {symbol}: not held")
            fill = quote * (1 - self.slippage)
            self.cash += fill * qty * (1 - self.fee_rate)
            pos.qty -= qty
            if pos.qty <= 1e-12:
                del self.positions[symbol]
        else:
            raise ValueError(f"bad side {side!r}")
        result = OrderResult(symbol, side, qty, fill, f"paper-{next(self._ids)}", "filled")
        self.trades.append(result)
        return result
