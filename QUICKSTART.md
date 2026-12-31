# Quick Start Guide

> New to algorithmic trading? This guide gives you a concrete path from zero to your first backtest or paper trade in under 30 minutes.

---

## Step 0: Before You Start

### What you need

| Skill level | Minimum requirements |
|-------------|---------------------|
| **Complete beginner** | Basic Python, a text editor, and curiosity |
| **Some coding experience** | Familiarity with pandas, REST APIs, and JSON |
| **Professional developer** | You can skip to the [Comparison Matrix](COMPARISON.md) |

### Essential concepts to understand first

1. **OHLCV data** — Open, High, Low, Close, Volume. The building block of almost all trading analysis.
2. **Backtesting** — Running a strategy on historical data to see how it would have performed. **Not** a guarantee of future results.
3. **Paper trading** — Simulated trading with real market data but fake money.
4. **API keys** — Credentials that let your code talk to a broker or data provider. Keep them secret.

---

## Path 1: "I want to backtest a simple strategy" (15 min)

### Goal
Download historical stock data and run a moving-average crossover strategy.

### 1. Install Python packages
```bash
pip install yfinance backtesting
```

### 2. Get data
```python
import yfinance as yf

# auto_adjust=True returns split- and dividend-adjusted prices;
# multi_level_index=False gives plain Open/High/Low/Close/Volume columns.
data = yf.download("AAPL", start="2020-01-01", end="2024-12-31",
                   auto_adjust=True, multi_level_index=False)
print(data.head())
```

### 3. Run a strategy
```python
from backtesting import Backtest, Strategy
from backtesting.lib import crossover
from backtesting.test import SMA

class SmaCross(Strategy):
    def init(self):
        self.sma1 = self.I(SMA, self.data.Close, 10)
        self.sma2 = self.I(SMA, self.data.Close, 30)

    def next(self):
        if crossover(self.sma1, self.sma2):
            self.buy()
        elif crossover(self.sma2, self.sma1):
            self.position.close()

bt = Backtest(data, SmaCross, cash=10_000, commission=0.002)
stats = bt.run()
print(stats)
bt.plot()
```

### What's happening here?
- `yfinance` pulls free end-of-day data from Yahoo Finance (unofficial access, so expect occasional rate limits)
- `backtesting.py` handles the simulation loop, accounting, and reporting
- The strategy buys when the 10-day SMA crosses above the 30-day SMA and exits when it crosses back below; it never goes short
- Compare `Return [%]` with `Buy & Hold Return [%]` in the output: a simple crossover often trails buying and holding, which is exactly the kind of result a backtest should surface before you risk money

### Next steps
- Try different assets (`SPY`, `BTC-USD`, `EURUSD=X`)
- Add a stop-loss: `self.buy(sl=self.data.Close[-1] * 0.95)`
- Read the [backtesting.py docs](https://kernc.github.io/backtesting.py/)

---

## Path 2: "I want to paper-trade U.S. stocks" (20 min)

### Goal
Connect to Alpaca and place a simulated order.

### 1. Sign up
- Create a free [Alpaca](https://alpaca.markets/) account
- Generate API keys (paper trading environment)

### 2. Install SDK
```bash
pip install alpaca-py
```

### 3. Place a paper trade
```python
import os

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce

# Paper-trading keys from environment variables; never hardcode keys in scripts
API_KEY = os.environ["ALPACA_API_KEY"]
SECRET_KEY = os.environ["ALPACA_SECRET_KEY"]

client = TradingClient(API_KEY, SECRET_KEY, paper=True)

# Check account
account = client.get_account()
print(f"Buying power: ${account.buying_power}")

# Place a market order
order = MarketOrderRequest(
    symbol="AAPL",
    qty=1,
    side=OrderSide.BUY,
    time_in_force=TimeInForce.DAY
)

client.submit_order(order)
print("Order submitted!")
```

### What's happening here?
- `paper=True` ensures no real money is at risk
- Alpaca's free plan includes real-time IEX data for U.S. equities; consolidated (SIP) data is a paid plan
- Set the keys first, e.g. `export ALPACA_API_KEY=...` (macOS/Linux) or `setx ALPACA_API_KEY ...` (Windows)
- Orders are simulated but executed against real market prices

### Next steps
- Fetch your positions: `client.get_all_positions()`
- Set up a scheduled script to run daily
- Read the [Alpaca docs](https://docs.alpaca.markets/)

---

## Path 3: "I want crypto market data" (10 min)

### Goal
Fetch real-time crypto prices using a free API.

### Option A: CoinGecko (no API key needed for light use)
```python
import requests

url = "https://api.coingecko.com/api/v3/simple/price"
params = {
    "ids": "bitcoin,ethereum",
    "vs_currencies": "usd",
    "include_24hr_change": "true"
}

response = requests.get(url, params=params, timeout=10)
response.raise_for_status()
data = response.json()

for coin, info in data.items():
    print(f"{coin}: ${info['usd']:,} (24h: {info['usd_24h_change']:.2f}%)")
```

### Option B: Binance (no API key for public data)

> `api.binance.com` is not available from the U.S.; U.S. users can use `api.binance.us` with the same path.

```python
import requests

url = "https://api.binance.com/api/v3/ticker/24hr"
params = {"symbol": "BTCUSDT"}

response = requests.get(url, params=params, timeout=10)
response.raise_for_status()
data = response.json()

print(f"BTC/USDT: ${float(data['lastPrice']):,.2f}")
print(f"24h change: {float(data['priceChangePercent']):.2f}%")
print(f"24h volume: {float(data['volume']):,.2f} BTC")
```

### What's happening here?
- Both APIs are free for basic public data
- CoinGecko is simpler but has stricter rate limits
- Binance provides more granular data but requires understanding of their API structure

### Next steps
- Build a price alert (check price every minute, send notification)
- Store historical data in a local database
- Try [CCXT](https://github.com/ccxt/ccxt) to access multiple exchanges with one interface

---

## Path 4: "I want to analyze my portfolio" (15 min)

### Goal
Calculate key metrics for a portfolio of stocks.

### 1. Install packages
```bash
pip install quantstats yfinance
```

### 2. Analyze returns
```python
import yfinance as yf
import quantstats as qs

# Download adjusted closing prices
spy = yf.download("SPY", start="2020-01-01", auto_adjust=True)["Close"]["SPY"]
portfolio = yf.download(["AAPL", "MSFT", "GOOGL"], start="2020-01-01", auto_adjust=True)["Close"]

# Equal-weighted portfolio, rebalanced daily
returns = portfolio.pct_change().dropna().mean(axis=1)
benchmark = spy.pct_change().dropna()

# Generate report
qs.reports.html(returns, benchmark=benchmark, output="report.html")
print("Report saved to report.html")
```

### What's happening here?
- `quantstats` calculates Sharpe ratio, max drawdown, CAGR, and dozens of other metrics
- Averaging daily returns means the portfolio is rebalanced to equal weights every day, which a real account would pay for in costs
- The benchmark (SPY) lets you evaluate whether your portfolio beats the market
- The HTML report is shareable and interactive

### Next steps
- Add transaction costs and rebalancing logic
- Test different weighting schemes (equal, market-cap, risk-parity)
- Try [PyPortfolioOpt](https://pyportfolioopt.readthedocs.io/) for optimization

---

## Path 5: "I want to replay a crypto order book"

### Goal

Rebuild the Binance spot BTC/USDT order book from recorded Level 2 (L2) snapshots and updates, then inspect the fills of one simulated market order in NautilusTrader. L2 records the aggregate size at each price level.

### 1. Download a free L2 sample

Tardis.dev makes the first UTC day of each month available without an API key. Download the [January 1, 2020 BTCUSDT archive](https://datasets.tardis.dev/v1/binance/incremental_book_L2/2020/01/01/BTCUSDT.csv.gz) (about 30 MB) as `binance_l2_btcusdt.csv.gz`. The `incremental_book_L2` file contains the opening snapshot and subsequent updates. A replacement snapshot resets the book after a reconnect. Keep the original row order and start at a snapshot if you trim the data. [Tardis CSV docs](https://docs.tardis.dev/downloadable-csv-files/data-types#incremental_book_l2)

```bash
curl -fL 'https://datasets.tardis.dev/v1/binance/incremental_book_L2/2020/01/01/BTCUSDT.csv.gz' -o binance_l2_btcusdt.csv.gz
```

### 2. Run the replay

Use a virtual environment with Python 3.12–3.14. This example uses the [NautilusTrader 1.231.0 API](https://github.com/nautechsystems/nautilus_trader/releases/tag/v1.231.0).

```bash
python -m pip install nautilus_trader==1.231.0
```

Save this as `replay_l2.py` next to the archive and run `python replay_l2.py`. The loader reads the compressed CSV directly. The example uses an opening slice of the file and drops the final batch because the read limit can cut it mid-update.

```python
from nautilus_trader.adapters.tardis import TardisCSVDataLoader
from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.backtest.models import LatencyModel, MakerTakerFeeModel
from nautilus_trader.config import BacktestEngineConfig, DataEngineConfig, LoggingConfig
from nautilus_trader.model.currencies import USDT
from nautilus_trader.model.data import OrderBookDeltas
from nautilus_trader.model.enums import AccountType, BookType, OmsType, OrderSide
from nautilus_trader.model.objects import Money
from nautilus_trader.test_kit.providers import TestInstrumentProvider
from nautilus_trader.trading.strategy import Strategy

instrument = TestInstrumentProvider.btcusdt_binance()
latency_ms = 50


class BuyOnce(Strategy):
    def __init__(self):
        super().__init__()
        self.submitted = False

    def on_start(self):
        self.subscribe_order_book_deltas(instrument.id, BookType.L2_MBP)

    def on_stop(self):
        self.unsubscribe_order_book_deltas(instrument.id)

    def on_order_book_deltas(self, _deltas):
        if self.submitted:
            return
        book = self.cache.order_book(instrument.id)
        bid, ask = book.best_bid_price(), book.best_ask_price()
        if bid is None or ask is None or bid >= ask:
            return
        self.submitted = True
        print(f"At submission: bid={bid}, ask={ask}, latency={latency_ms} ms")
        self.submit_order(self.order_factory.market(
            instrument_id=instrument.id,
            order_side=OrderSide.BUY,
            quantity=instrument.make_qty(0.5),
        ))


loader = TardisCSVDataLoader(
    instrument_id=instrument.id,
    price_precision=instrument.price_precision,
    size_precision=instrument.size_precision,
)
deltas = loader.load_deltas("binance_l2_btcusdt.csv.gz", limit=50_000)
batches = OrderBookDeltas.batch(deltas)[:-1]

engine = BacktestEngine(BacktestEngineConfig(
    data_engine=DataEngineConfig(emit_quotes_from_book=True),
    logging=LoggingConfig(log_level="WARNING"),
    run_analysis=False,
))
try:
    engine.add_venue(
        venue=instrument.id.venue,
        oms_type=OmsType.NETTING,
        account_type=AccountType.CASH,
        starting_balances=[Money(10_000, USDT)],
        book_type=BookType.L2_MBP,
        latency_model=LatencyModel(base_latency_nanos=latency_ms * 1_000_000),
        fee_model=MakerTakerFeeModel(),
        liquidity_consumption=True,
        trade_execution=False,
    )
    engine.add_instrument(instrument)
    engine.add_data(batches)
    engine.add_strategy(BuyOnce())
    engine.run()
    fills = engine.trader.generate_fills_report()
    if fills.empty:
        print("No simulated fills.")
    else:
        print(fills[["last_qty", "last_px", "commission"]].to_string(index=False))
finally:
    engine.dispose()
```

### 3. Read the fills and test the assumptions

On this sample, the best ask at submission was 7,196.18 USDT. The 0.5 BTC order filled across five price levels at a volume-weighted average of 7,196.30 USDT with a 50 ms delay and 7,196.25 USDT with zero delay.

- **Spread and depth.** Compare the simulated fill prices and quantities with the best ask at submission. A market buy can fill across several ask levels if the best ask has insufficient displayed size. `liquidity_consumption=True` tracks consumed size between updates. The historical feed stays fixed, so the replay cannot model how other traders would react to your order.
- **Latency and fees.** Change `latency_ms` from `50` to `0` and rerun. The 50 ms delay is a fixed assumption for order arrival. The test instrument supplies a 0.10% taker fee for this example. Use the fee schedule and measured delays for your own setup when evaluating a strategy.
- **Passive orders.** This run uses book updates and a market order. L2 gives size at a price level, so it leaves your exact position in the queue unknown. To test passive limit orders, add recorded trades and evaluate a queue or fill model. Report how the results change under different assumptions. [NautilusTrader matching and fills](https://github.com/nautechsystems/nautilus_trader/blob/v1.231.0/docs/concepts/backtesting/fill-prices-and-matching.md)

---

## Common Pitfalls for Beginners

### 1. Overfitting
**Problem**: Your strategy looks perfect on historical data but fails in live trading.
**Solution**: Use out-of-sample testing, walk-forward analysis, and keep your strategy simple.

### 2. Ignoring costs
**Problem**: Backtests assume zero commissions and perfect execution.
**Solution**: Always include realistic commission, slippage, and market-impact assumptions.

### 3. Data leakage
**Problem**: Using information that wouldn't have been available at the time.
**Solution**: Be paranoid about timestamps. Use event time, not calendar time.

### 4. Survivorship bias
**Problem**: Only testing on companies that are still around.
**Solution**: Include delisted tickers or acknowledge the limitation.

### 5. Going live too early
**Problem**: Skipping paper trading and risking real money.
**Solution**: Paper trade for at least 3 months before going live. Track every discrepancy.

---

## Recommended Learning Path

| Week | Focus | Tools |
|------|-------|-------|
| 1–2 | Backtesting basics | backtesting.py, yfinance |
| 3–4 | Data handling & indicators | pandas, NumPy, TA-Lib or `ta` |
| 5–6 | Paper trading | Alpaca, CCXT (crypto) |
| 7–8 | Portfolio analysis | quantstats, PyPortfolioOpt |
| 9–12 | Advanced topics | vectorbt (speed), NautilusTrader (production) |

---

## Need Help?

- **Stack Overflow** — Tag questions with `[algorithmic-trading]`, `[pandas]`, `[alpaca]`
- **Reddit** — r/algotrading, r/quantfinance
- **Discord** — Many communities exist for specific tools (check each tool's GitHub for invites)
- **This repo** — For questions about the list itself, open an [issue](https://github.com/lentrade/trading-awesome/issues/new/choose)

---

## One-Line Starters

Copy-paste these to get started instantly:

```bash
# Full beginner stack
pip install yfinance backtesting quantstats

# Crypto + trading stack
pip install ccxt pandas numpy

# Production stack
pip install nautilus_trader vectorbt

# All-in-one research stack
pip install yfinance backtesting quantstats pyportfolioopt
```

---

**Remember**: Every expert was once a beginner. Start simple, stay curious, and never risk money you can't afford to lose. 🚀
