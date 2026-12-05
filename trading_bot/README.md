# Short-term trading bot

An automated trading bot with a pluggable broker layer, a momentum strategy
(EMA crossover with an RSI filter), hard risk limits, a backtester, and a dry-run mode.

## Read this first

- **No bot can promise income.** Most short-term retail traders lose money once
  fees, spreads and slippage are counted. This bot gives you a disciplined,
  testable process. It does not give you an edge. Backtest it, dry-run it for
  weeks, and only risk money you can afford to lose.
- **Fidelity** offers no public API for retail trading, so no bot can place
  Fidelity trades.
- **Robinhood** has an official API **for crypto only**. Stock bots for Robinhood
  rely on unofficial, reverse-engineered logins that break Robinhood's terms and can
  get an account restricted, so they aren't included.
- For **stocks** this bot uses **Alpaca**, a commission-free broker with an official
  API and a free paper-trading account.
- US margin accounts may face **pattern day trader** limits on frequent stock day
  trades. Check your broker's current rules. Crypto isn't subject to them.
- Taxes: short-term gains are taxed as ordinary income. Keep records.

## Supported brokers

| `broker`           | Assets      | Notes |
|--------------------|-------------|-------|
| `alpaca`           | US stocks   | Uses your Alpaca **paper** account unless `ALPACA_LIVE_ACCOUNT=1` |
| `robinhood_crypto` | Crypto      | Official Robinhood Crypto Trading API, Ed25519-signed requests |
| `paper`            | Simulated   | Used by the backtester |

## Setup

```bash
cd trading_bot
pip install -r requirements.txt
cp config.example.yaml config.yaml   # edit symbols, risk, strategy
cp .env.example .env                 # fill in API keys, then: set -a; source .env; set +a
python -m pytest -q tests
```

## Usage

```bash
# 1. Backtest on real history (CSV with a timestamp/date column and a close column)
python main.py backtest --csv spy_1min.csv --config config.yaml --fee 0.0 --slippage 0.0005
#    For Robinhood crypto, account for its spread: try --slippage 0.003 or higher

# 2. Dry run: real live quotes, simulated fills, no money at risk
python main.py run --config config.yaml

# 3. Live: needs `mode: live` in config AND --live AND typing a confirmation
python main.py run --config config.yaml --live
```

`python main.py backtest` with no CSV runs on random synthetic prices. It only
checks that everything works and says nothing about real performance.

## How it trades

Each poll (`poll_seconds`) the bot:

1. Fetches the latest price for each symbol and appends it to its history.
2. Checks the daily loss limit. If equity has fallen `daily_loss_limit_pct` since the
   start of the day, it closes positions and stops trading until tomorrow.
3. For open positions: exits on stop-loss, take-profit, or a bearish EMA cross.
4. For flat symbols: buys on a bullish EMA cross when RSI isn't overbought. It sizes
   the order so that hitting the stop loses about `risk_per_trade_pct` of equity,
   capped by `max_position_pct`, available cash, `max_open_positions` and `max_trades_per_day`.

The bot never uses margin and never shorts. Entry prices are saved to `bot_state.json`
in live mode so a restart doesn't lose stop-loss tracking.

## Layout

```
bot/brokers/base.py              Broker interface
bot/brokers/alpaca.py            Alpaca REST adapter
bot/brokers/robinhood_crypto.py  Robinhood Crypto adapter
bot/brokers/paper.py             Simulated broker (fees + slippage)
bot/strategy.py                  EMA/RSI signals. Swap in your own here.
bot/risk.py                      Position sizing, stops, kill switch
bot/engine.py                    Trading loop
bot/backtest.py                  Historical replay + report
main.py                          CLI
```

To try another strategy, write a class with `warmup` and `signal(closes) -> "buy"|"sell"|"hold"`
and pass it to the `Engine`.
