"""Signal generation. Pure functions over a list of closing prices (oldest first)."""
from __future__ import annotations

from dataclasses import dataclass


def ema(values: list[float], period: int) -> list[float]:
    if not values:
        return []
    k = 2 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi(values: list[float], period: int = 14) -> float | None:
    """Wilder's RSI of the last bar; None until there's enough data."""
    if len(values) <= period:
        return None
    gains = losses = 0.0
    for a, b in zip(values[:period], values[1:period + 1]):
        d = b - a
        gains += max(d, 0)
        losses += max(-d, 0)
    avg_gain, avg_loss = gains / period, losses / period
    for a, b in zip(values[period:], values[period + 1:]):
        d = b - a
        avg_gain = (avg_gain * (period - 1) + max(d, 0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-d, 0)) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - 100 / (1 + rs)


@dataclass
class EmaCrossRsi:
    """Momentum strategy for short-term trades.

    BUY  when the fast EMA crosses above the slow EMA and RSI isn't overbought.
    SELL when the fast EMA crosses back below the slow EMA.
    Stop-loss / take-profit exits are handled by the risk manager.
    """

    fast: int = 9
    slow: int = 21
    rsi_period: int = 14
    rsi_max_entry: float = 70.0

    @property
    def warmup(self) -> int:
        return max(self.slow, self.rsi_period) + 2

    def signal(self, closes: list[float]) -> str:
        if len(closes) < self.warmup:
            return "hold"
        f, s = ema(closes, self.fast), ema(closes, self.slow)
        crossed_up = f[-2] <= s[-2] and f[-1] > s[-1]
        crossed_down = f[-2] >= s[-2] and f[-1] < s[-1]
        if crossed_up:
            r = rsi(closes, self.rsi_period)
            if r is not None and r < self.rsi_max_entry:
                return "buy"
        if crossed_down:
            return "sell"
        return "hold"
