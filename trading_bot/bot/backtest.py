"""Replay historical prices through the same engine used live."""
from __future__ import annotations

import csv
import math
import random
from dataclasses import dataclass

from .brokers.paper import PaperBroker
from .engine import Engine
from .risk import RiskConfig, RiskManager
from .strategy import EmaCrossRsi


def load_csv(path: str) -> list[tuple[str, float]]:
    """CSV with a timestamp column (date/time/timestamp) and a close column."""
    rows = []
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        cols = {c.lower(): c for c in reader.fieldnames or []}
        ts_col = next((cols[c] for c in ("timestamp", "datetime", "date", "time") if c in cols), None)
        close_col = next((cols[c] for c in ("close", "adj close", "price") if c in cols), None)
        if not ts_col or not close_col:
            raise ValueError(f"{path}: need a timestamp/date column and a close/price column")
        for r in reader:
            if r[close_col]:
                rows.append((r[ts_col], float(r[close_col])))
    return rows


def synthetic_prices(n: int = 5000, start: float = 100.0, drift: float = 0.0,
                     vol: float = 0.002, bars_per_day: int = 390, seed: int = 1) -> list[tuple[str, float]]:
    """Random-walk minute bars. Useful for testing the plumbing, NOT for judging a strategy."""
    rng = random.Random(seed)
    price, out = start, []
    for i in range(n):
        price *= math.exp(drift + vol * rng.gauss(0, 1))
        out.append((f"day-{i // bars_per_day:04d}", price))
    return out


@dataclass
class BacktestResult:
    start_equity: float
    end_equity: float
    buy_hold_return: float
    max_drawdown: float
    trades: int
    round_trips: int
    win_rate: float
    halted_days: int

    @property
    def total_return(self) -> float:
        return self.end_equity / self.start_equity - 1

    def report(self) -> str:
        return "\n".join([
            f"Start equity     : ${self.start_equity:,.2f}",
            f"End equity       : ${self.end_equity:,.2f}",
            f"Strategy return  : {self.total_return:+.2%}",
            f"Buy & hold return: {self.buy_hold_return:+.2%}",
            f"Max drawdown     : {self.max_drawdown:.2%}",
            f"Orders filled    : {self.trades}",
            f"Round trips      : {self.round_trips}  (win rate {self.win_rate:.0%})",
            f"Days halted      : {self.halted_days}",
        ])


def run_backtest(series: list[tuple[str, float]], symbol: str = "TEST",
                 cash: float = 10_000.0, fee_rate: float = 0.0, slippage: float = 0.0005,
                 strategy: EmaCrossRsi | None = None, risk_cfg: RiskConfig | None = None) -> BacktestResult:
    broker = PaperBroker(cash=cash, fee_rate=fee_rate, slippage=slippage)
    risk = RiskManager(risk_cfg or RiskConfig())
    engine = Engine(broker, strategy or EmaCrossRsi(), risk, [symbol])

    peak, max_dd = cash, 0.0
    for ts, price in series:
        broker.set_price(symbol, price)
        engine.tick(day=str(ts)[:10])
        eq = broker.equity()
        peak = max(peak, eq)
        max_dd = max(max_dd, 1 - eq / peak)

    if symbol in broker.positions:  # close out at the end
        broker.market_order(symbol, "sell", broker.positions[symbol].qty)

    wins = sum(1 for p in engine.closed_pnl if p > 0)
    rts = len(engine.closed_pnl)
    return BacktestResult(
        start_equity=cash,
        end_equity=broker.cash,
        buy_hold_return=series[-1][1] / series[0][1] - 1 if series else 0.0,
        max_drawdown=max_dd,
        trades=len(broker.trades),
        round_trips=rts,
        win_rate=wins / rts if rts else 0.0,
        halted_days=sum(1 for m in risk.log if "halting" in m),
    )
