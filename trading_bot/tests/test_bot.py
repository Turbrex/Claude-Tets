import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bot.backtest import run_backtest, synthetic_prices
from bot.brokers.paper import PaperBroker
from bot.engine import Engine
from bot.risk import RiskConfig, RiskManager
from bot.strategy import EmaCrossRsi, ema, rsi


def test_ema_and_rsi_basics():
    assert ema([1, 1, 1], 3) == [1, 1, 1]
    assert rsi(list(range(1, 30))) == 100.0
    assert rsi([1, 2]) is None
    falling = list(range(30, 0, -1))
    assert rsi(falling) < 1


def test_strategy_buys_on_cross_up_and_sells_on_cross_down():
    s = EmaCrossRsi(fast=3, slow=8, rsi_period=5, rsi_max_entry=101)
    down = [100 - i for i in range(20)]
    signals = [s.signal(down + [80 + 3 * i for i in range(k)]) for k in range(1, 10)]
    assert "buy" in signals
    up = [100 + i for i in range(20)]
    signals = [s.signal(up + [119 - 3 * i for i in range(k)]) for k in range(1, 10)]
    assert "sell" in signals


def test_position_size_respects_caps():
    rm = RiskManager(RiskConfig(risk_per_trade_pct=0.01, stop_loss_pct=0.02, max_position_pct=0.2))
    # 1% of 10k = $100 risk / 2% stop = $5000 notional, capped at 20% = $2000
    assert rm.position_size(10_000, 10_000, 100) == pytest.approx(20)
    assert rm.position_size(10_000, 500, 100) == pytest.approx(4.9)  # cash cap


def test_stop_loss_and_take_profit():
    rm = RiskManager(RiskConfig(stop_loss_pct=0.02, take_profit_pct=0.04))
    assert rm.exit_reason(100, 97.9) == "stop_loss"
    assert rm.exit_reason(100, 104.1) == "take_profit"
    assert rm.exit_reason(100, 101) is None


def test_daily_loss_limit_halts_and_resets():
    rm = RiskManager(RiskConfig(daily_loss_limit_pct=0.03))
    rm.new_tick("d1", 10_000)
    rm.new_tick("d1", 9_600)
    assert rm.halted and not rm.can_enter(0)
    rm.new_tick("d2", 9_600)
    assert not rm.halted


def test_paper_broker_rejects_overspend_and_tracks_cash():
    b = PaperBroker(cash=1000, slippage=0)
    b.set_price("X", 100)
    with pytest.raises(ValueError):
        b.market_order("X", "buy", 11)
    b.market_order("X", "buy", 5)
    b.set_price("X", 110)
    b.market_order("X", "sell", 5)
    assert b.cash == pytest.approx(1050)
    assert not b.positions


def test_engine_stop_loss_exit():
    b = PaperBroker(cash=10_000, slippage=0)
    eng = Engine(b, EmaCrossRsi(), RiskManager(RiskConfig()), ["X"])
    b.set_price("X", 100)
    b.market_order("X", "buy", 10)
    eng.entries["X"] = 100
    b.set_price("X", 97)
    eng.tick("d1")
    assert "X" not in b.positions
    assert eng.closed_pnl == [pytest.approx(-30)]


def test_backtest_runs_and_never_goes_negative():
    res = run_backtest(synthetic_prices(n=3000, seed=7))
    assert res.end_equity > 0
    assert 0 <= res.max_drawdown < 1
    assert res.trades % 2 == 0  # every buy is closed out


def test_robinhood_signature_verifies():
    nacl = pytest.importorskip("nacl.signing")
    from bot.brokers.robinhood_crypto import RobinhoodCryptoBroker

    sk = nacl.SigningKey.generate()
    broker = RobinhoodCryptoBroker("key-123", base64.b64encode(bytes(sk)).decode())
    h = broker._headers("GET", "/api/v1/crypto/trading/accounts/", "")
    msg = f"key-123{h['x-timestamp']}/api/v1/crypto/trading/accounts/GET".encode()
    sk.verify_key.verify(msg, base64.b64decode(h["x-signature"]))
