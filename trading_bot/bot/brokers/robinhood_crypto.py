"""Robinhood Crypto Trading API adapter (official API).

Robinhood only offers an official API for crypto. Create a key at
robinhood.com -> Account -> Settings -> Crypto -> API Trading. You generate an
Ed25519 key pair, register the PUBLIC key with Robinhood, and keep the PRIVATE
key (base64) yourself. Docs: https://docs.robinhood.com/crypto/trading/

Each request is signed: base64(ed25519_sign(api_key + timestamp + path + method + body)).
Robinhood's crypto API has no historical candles, so the engine builds its
price history by polling quotes.
"""
from __future__ import annotations

import base64
import json
import time
import uuid

import requests

from .base import Broker, OrderResult, Position

BASE_URL = "https://trading.robinhood.com"


class RobinhoodCryptoBroker(Broker):
    name = "robinhood_crypto"

    def __init__(self, api_key: str, private_key_b64: str, timeout: float = 10.0):
        from nacl.signing import SigningKey  # imported lazily so other brokers don't need PyNaCl

        if not api_key or not private_key_b64:
            raise ValueError("Robinhood API key and private key are required")
        self.api_key = api_key
        self.signing_key = SigningKey(base64.b64decode(private_key_b64))
        self.timeout = timeout
        self.session = requests.Session()

    # --- low-level -------------------------------------------------------
    def _headers(self, method: str, path: str, body: str) -> dict[str, str]:
        ts = str(int(time.time()))
        message = f"{self.api_key}{ts}{path}{method}{body}"
        signature = self.signing_key.sign(message.encode()).signature
        return {
            "x-api-key": self.api_key,
            "x-signature": base64.b64encode(signature).decode(),
            "x-timestamp": ts,
            "Content-Type": "application/json; charset=utf-8",
        }

    def _request(self, method: str, path: str, payload: dict | None = None) -> dict:
        body = json.dumps(payload) if payload is not None else ""
        resp = self.session.request(method, BASE_URL + path, data=body or None,
                                    headers=self._headers(method, path, body), timeout=self.timeout)
        if resp.status_code >= 400:
            raise RuntimeError(f"Robinhood {method} {path} -> {resp.status_code}: {resp.text}")
        return resp.json() if resp.content else {}

    # --- Broker interface ------------------------------------------------
    def get_price(self, symbol: str) -> float:
        data = self._request("GET", f"/api/v1/crypto/marketdata/best_bid_ask/?symbol={symbol}")
        quote = data["results"][0]
        bid = float(quote.get("bid_inclusive_of_sell_spread", quote.get("price")))
        ask = float(quote.get("ask_inclusive_of_buy_spread", quote.get("price")))
        return (bid + ask) / 2

    def get_cash(self) -> float:
        data = self._request("GET", "/api/v1/crypto/trading/accounts/")
        return float(data["buying_power"])

    def get_positions(self) -> dict[str, Position]:
        data = self._request("GET", "/api/v1/crypto/trading/holdings/")
        out: dict[str, Position] = {}
        for h in data.get("results", []):
            qty = float(h.get("quantity_available_for_trading", h.get("total_quantity", 0)))
            if qty > 0:
                symbol = f"{h['asset_code']}-USD"
                # Holdings don't include cost basis; the engine tracks entry prices itself.
                out[symbol] = Position(symbol, qty, 0.0)
        return out

    def market_order(self, symbol: str, side: str, qty: float) -> OrderResult:
        payload = {
            "client_order_id": str(uuid.uuid4()),
            "side": side,
            "type": "market",
            "symbol": symbol,
            "market_order_config": {"asset_quantity": f"{qty:.8f}".rstrip("0").rstrip(".")},
        }
        data = self._request("POST", "/api/v1/crypto/trading/orders/", payload)
        price = float(data.get("average_price") or 0) or self.get_price(symbol)
        return OrderResult(symbol, side, qty, price, data.get("id", ""), data.get("state", "submitted"))
