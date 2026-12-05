"""The trading loop: pull prices, ask the strategy, apply risk rules, place orders."""
from __future__ import annotations

import json
import logging
from collections import deque
from pathlib import Path

from .brokers.base import Broker
from .risk import RiskManager
from .strategy import EmaCrossRsi

log = logging.getLogger("bot")


class Engine:
    def __init__(self, broker: Broker, strategy: EmaCrossRsi, risk: RiskManager,
                 symbols: list[str], state_file: str | None = None, history_len: int = 300):
        self.broker = broker
        self.strategy = strategy
        self.risk = risk
        self.symbols = symbols
        self.state_file = Path(state_file) if state_file else None
        self.history: dict[str, deque[float]] = {s: deque(maxlen=history_len) for s in symbols}
        self.entries: dict[str, float] = {}  # entry price per symbol (some brokers don't report it)
        self.closed_pnl: list[float] = []
        self._load_state()

    # --- persistence so a restart doesn't forget entry prices ------------
    def _load_state(self) -> None:
        if self.state_file and self.state_file.exists():
            self.entries = json.loads(self.state_file.read_text()).get("entries", {})

    def _save_state(self) -> None:
        if self.state_file:
            self.state_file.write_text(json.dumps({"entries": self.entries}, indent=2))

    def warm_up(self) -> None:
        for s in self.symbols:
            for p in self.broker.get_history(s, self.history[s].maxlen or 300):
                self.history[s].append(p)

    # --- one pass over all symbols ----------------------------------------
    def tick(self, day: str) -> None:
        prices = {s: self.broker.get_price(s) for s in self.symbols}
        for s, p in prices.items():
            self.history[s].append(p)

        self.risk.new_tick(day, self.broker.equity())
        positions = self.broker.get_positions()

        if self.risk.halted:
            for s, pos in positions.items():
                if s in self.symbols:
                    self._sell(s, pos.qty, prices[s], "daily_loss_limit")
            return

        for s in self.symbols:
            price, pos = prices[s], positions.get(s)
            sig = self.strategy.signal(list(self.history[s]))
            if pos:
                entry = self.entries.get(s) or pos.avg_price
                reason = self.risk.exit_reason(entry, price) or ("signal" if sig == "sell" else None)
                if reason:
                    self._sell(s, pos.qty, price, reason)
            elif sig == "buy" and self.risk.can_enter(len(positions)):
                qty = self.risk.position_size(self.broker.equity(), self.broker.get_cash(), price)
                if qty > 0:
                    self._buy(s, qty, price)
                    positions = self.broker.get_positions()

    def _buy(self, symbol: str, qty: float, price: float) -> None:
        try:
            res = self.broker.market_order(symbol, "buy", qty)
        except Exception as e:  # keep the loop alive; log and move on
            log.error("BUY %s failed: %s", symbol, e)
            return
        self.entries[symbol] = res.price or price
        self.risk.record_trade()
        self._save_state()
        log.info("BUY  %s qty=%.6f @ %.4f", symbol, qty, res.price)

    def _sell(self, symbol: str, qty: float, price: float, reason: str) -> None:
        try:
            res = self.broker.market_order(symbol, "sell", qty)
        except Exception as e:
            log.error("SELL %s failed: %s", symbol, e)
            return
        entry = self.entries.pop(symbol, 0.0)
        if entry:
            self.closed_pnl.append((res.price - entry) * qty)
        self.risk.record_trade()
        self._save_state()
        log.info("SELL %s qty=%.6f @ %.4f (%s)", symbol, qty, res.price, reason)
