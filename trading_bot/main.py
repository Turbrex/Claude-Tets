"""Command-line entry point.

  python main.py backtest --csv data.csv          # replay history
  python main.py backtest                         # synthetic data (plumbing check only)
  python main.py run --config config.yaml         # dry run: live quotes, simulated fills
  python main.py run --config config.yaml --live  # real orders (asks for confirmation)
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime, timezone

from bot.backtest import load_csv, run_backtest, synthetic_prices
from bot.brokers.paper import PaperBroker
from bot.config import load_settings, make_live_broker
from bot.engine import Engine
from bot.risk import RiskManager


def cmd_backtest(args) -> None:
    if not args.verbose:
        logging.getLogger("bot").setLevel(logging.WARNING)
    settings = load_settings(args.config)
    series = load_csv(args.csv) if args.csv else synthetic_prices()
    if not args.csv:
        print("No --csv given: using random synthetic prices. This only checks that the bot runs;\n"
              "results on random data say nothing about real-market performance.\n")
    result = run_backtest(series, symbol=args.symbol, cash=settings.paper_cash, fee_rate=args.fee,
                          slippage=args.slippage, strategy=settings.strategy, risk_cfg=settings.risk)
    print(result.report())


def cmd_run(args) -> None:
    settings = load_settings(args.config)
    if settings.broker == "paper":
        sys.exit("broker 'paper' has no live quotes; set broker to alpaca or robinhood_crypto "
                 "(dry_run mode still simulates the fills), or use the backtest command.")

    live = args.live and settings.mode == "live"
    if args.live and not live:
        sys.exit("--live also requires `mode: live` in the config file.")

    real = make_live_broker(settings.broker, live)
    if live:
        print(f"LIVE TRADING on {settings.broker} with real money. Symbols: {settings.symbols}")
        if input("Type 'I accept the risk' to continue: ").strip() != "I accept the risk":
            sys.exit("Aborted.")
        broker = real
    else:
        print(f"DRY RUN: live {settings.broker} quotes, simulated ${settings.paper_cash:,.0f} account.")
        broker = PaperBroker(cash=settings.paper_cash, price_source=real)

    engine = Engine(broker, settings.strategy, RiskManager(settings.risk), settings.symbols,
                    state_file=settings.state_file if live else None)
    engine.warm_up()
    while True:
        try:
            engine.tick(day=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
            logging.info("equity=%.2f cash=%.2f positions=%s", broker.equity(), broker.get_cash(),
                         {s: round(p.qty, 6) for s, p in broker.get_positions().items()})
        except KeyboardInterrupt:
            raise
        except Exception as e:
            logging.error("tick failed: %s", e)
        time.sleep(settings.poll_seconds)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(description="Short-term trading bot")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("backtest", help="replay historical or synthetic prices")
    b.add_argument("--csv", help="CSV with timestamp + close columns")
    b.add_argument("--symbol", default="TEST")
    b.add_argument("--config")
    b.add_argument("--fee", type=float, default=0.0, help="fee per fill as a fraction, e.g. 0.006")
    b.add_argument("--slippage", type=float, default=0.0005)
    b.add_argument("-v", "--verbose", action="store_true", help="log every trade")
    b.set_defaults(func=cmd_backtest)

    r = sub.add_parser("run", help="run the bot against a real broker")
    r.add_argument("--config", required=True)
    r.add_argument("--live", action="store_true", help="place real orders")
    r.set_defaults(func=cmd_run)

    args = p.parse_args()
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
