"""Alpaca adapter for US stocks (official API, free paper trading).

Sign up at alpaca.markets, create paper-trading API keys, and keep
paper=True until you've watched the bot behave for weeks.
Docs: https://docs.alpaca.markets/
"""
from __future__ import annotations

import requests

from .base import Broker, OrderResult, Position

PAPER_URL = "https://paper-api.alpaca.markets"
LIVE_URL = "https://api.alpaca.markets"
DATA_URL = "https://data.alpaca.markets"


class AlpacaBroker(Broker):
    name = "alpaca"

    def __init__(self, key_id: str, secret_key: str, paper: bool = True, timeout: float = 10.0):
        if not key_id or not secret_key:
            raise ValueError("Alpaca key id and secret are required")
        self.base = PAPER_URL if paper else LIVE_URL
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret_key})

    def _get(self, url: str, **params) -> dict | list:
        resp = self.session.get(url, params=params or None, timeout=self.timeout)
        if resp.status_code >= 400:
            raise RuntimeError(f"Alpaca GET {url} -> {resp.status_code}: {resp.text}")
        return resp.json()

    def get_price(self, symbol: str) -> float:
        data = self._get(f"{DATA_URL}/v2/stocks/{symbol}/trades/latest")
        return float(data["trade"]["p"])

    def get_history(self, symbol: str, limit: int) -> list[float]:
        data = self._get(f"{DATA_URL}/v2/stocks/{symbol}/bars", timeframe="1Min", limit=limit, feed="iex")
        return [float(b["c"]) for b in (data.get("bars") or [])]

    def get_cash(self) -> float:
        # Use cash, not buying_power, so the bot never trades on margin.
        return float(self._get(f"{self.base}/v2/account")["cash"])

    def get_positions(self) -> dict[str, Position]:
        return {
            p["symbol"]: Position(p["symbol"], float(p["qty"]), float(p["avg_entry_price"]))
            for p in self._get(f"{self.base}/v2/positions")
        }

    def market_order(self, symbol: str, side: str, qty: float) -> OrderResult:
        payload = {"symbol": symbol, "qty": str(round(qty, 6)), "side": side,
                   "type": "market", "time_in_force": "day"}
        resp = self.session.post(f"{self.base}/v2/orders", json=payload, timeout=self.timeout)
        if resp.status_code >= 400:
            raise RuntimeError(f"Alpaca order -> {resp.status_code}: {resp.text}")
        data = resp.json()
        price = float(data.get("filled_avg_price") or 0) or self.get_price(symbol)
        return OrderResult(symbol, side, qty, price, data["id"], data["status"])
