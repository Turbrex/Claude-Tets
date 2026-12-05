"""Risk controls. These matter more than the strategy: they decide how much
you can lose when the strategy is wrong, which it often will be."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RiskConfig:
    risk_per_trade_pct: float = 0.01   # lose at most ~1% of equity if the stop is hit
    stop_loss_pct: float = 0.02        # exit if price falls 2% below entry
    take_profit_pct: float = 0.04      # exit if price rises 4% above entry
    max_position_pct: float = 0.20     # never put more than 20% of equity in one symbol
    max_open_positions: int = 3
    max_trades_per_day: int = 10
    daily_loss_limit_pct: float = 0.03  # halt for the day after a 3% drawdown from day start
    min_order_value: float = 1.0


@dataclass
class RiskManager:
    cfg: RiskConfig
    day: str | None = None
    day_start_equity: float = 0.0
    trades_today: int = 0
    halted: bool = False
    log: list[str] = field(default_factory=list)

    def new_tick(self, day: str, equity: float) -> None:
        """Reset daily counters when the date changes; trip the kill switch on big losses."""
        if day != self.day:
            self.day, self.day_start_equity = day, equity
            self.trades_today, self.halted = 0, False
        if not self.halted and self.day_start_equity > 0:
            drawdown = 1 - equity / self.day_start_equity
            if drawdown >= self.cfg.daily_loss_limit_pct:
                self.halted = True
                self.log.append(f"{day}: daily loss limit hit ({drawdown:.2%}), halting")

    def can_enter(self, open_positions: int) -> bool:
        return (not self.halted
                and open_positions < self.cfg.max_open_positions
                and self.trades_today < self.cfg.max_trades_per_day)

    def position_size(self, equity: float, cash: float, price: float) -> float:
        """Quantity sized so that hitting the stop loses ~risk_per_trade_pct of equity."""
        if price <= 0:
            return 0.0
        risk_dollars = equity * self.cfg.risk_per_trade_pct
        notional = risk_dollars / self.cfg.stop_loss_pct
        notional = min(notional, equity * self.cfg.max_position_pct, cash * 0.98)
        if notional < self.cfg.min_order_value:
            return 0.0
        return notional / price

    def exit_reason(self, entry: float, price: float) -> str | None:
        if entry <= 0:
            return None
        change = price / entry - 1
        if change <= -self.cfg.stop_loss_pct:
            return "stop_loss"
        if change >= self.cfg.take_profit_pct:
            return "take_profit"
        return None

    def record_trade(self) -> None:
        self.trades_today += 1
