"""Load settings from config.yaml; secrets come from environment variables only."""
from __future__ import annotations

import os
from dataclasses import dataclass, field, fields

import yaml

from .risk import RiskConfig
from .strategy import EmaCrossRsi


@dataclass
class Settings:
    broker: str = "paper"            # paper | alpaca | robinhood_crypto
    mode: str = "dry_run"            # dry_run (simulated fills on live quotes) | live
    symbols: list[str] = field(default_factory=lambda: ["SPY"])
    poll_seconds: int = 60
    paper_cash: float = 10_000.0
    state_file: str = "bot_state.json"
    strategy: EmaCrossRsi = field(default_factory=EmaCrossRsi)
    risk: RiskConfig = field(default_factory=RiskConfig)


def _build(cls, data: dict | None):
    data = data or {}
    known = {f.name for f in fields(cls)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"unknown {cls.__name__} keys: {sorted(unknown)}")
    return cls(**data)


def load_settings(path: str | None) -> Settings:
    raw = {}
    if path:
        with open(path) as f:
            raw = yaml.safe_load(f) or {}
    strategy = _build(EmaCrossRsi, raw.pop("strategy", None))
    risk = _build(RiskConfig, raw.pop("risk", None))
    s = _build(Settings, raw)
    s.strategy, s.risk = strategy, risk
    if s.mode not in ("dry_run", "live"):
        raise ValueError("mode must be dry_run or live")
    return s


def make_live_broker(name: str, live: bool):
    """Build the real broker client from environment variables."""
    if name == "alpaca":
        from .brokers.alpaca import AlpacaBroker
        # Alpaca's own paper account is used unless the user explicitly runs live.
        return AlpacaBroker(os.environ.get("ALPACA_KEY_ID", ""), os.environ.get("ALPACA_SECRET_KEY", ""),
                            paper=not live or os.environ.get("ALPACA_LIVE_ACCOUNT") != "1")
    if name == "robinhood_crypto":
        from .brokers.robinhood_crypto import RobinhoodCryptoBroker
        return RobinhoodCryptoBroker(os.environ.get("ROBINHOOD_API_KEY", ""),
                                     os.environ.get("ROBINHOOD_PRIVATE_KEY", ""))
    raise ValueError(f"unknown broker {name!r}")
