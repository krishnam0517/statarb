# statarb: Event-Driven Statistical Arbitrage Trading Platform

An event-driven backtesting and quantitative research framework in Python 3.11, built to prevent lookahead bias and to model realistic market frictions.

---

## Architecture

Components are decoupled and communicate only through a thread-safe `queue.Queue` of events.

```
ParquetDataHandler ──MarketEvent──▶ ┐
Strategy           ──SignalEvent──▶ ├──▶ Event Queue ──▶ dispatch loop
Portfolio          ──OrderEvent───▶ │
ExecutionHandler   ──FillEvent────▶ ┘
```

Event flow for each bar:

1. `ParquetDataHandler` streams the next bar and emits a `MarketEvent`.
2. `Strategy` (Z-Score or Kalman) consumes it and emits a `SignalEvent`.
3. `Portfolio` applies sizing and risk rules and emits an `OrderEvent`.
4. `ExecutionHandler` simulates the fill and emits a `FillEvent`.
5. `Portfolio` updates positions and cash, then records the equity curve for performance analytics.

---

## Core Features

- **Zero lookahead bias:** sequential bar streaming with point-in-time validation unit tests (`tests/test_no_lookahead.py`).
- **Cointegration and filtering:** PCA asset clustering, Engle-Granger and Johansen tests, Benjamini-Hochberg FDR correction, and Ornstein-Uhlenbeck half-life / Hurst exponent filters.
- **Dynamic hedge ratios:** static OLS, rolling OLS, and a custom linear Kalman filter, with side-by-side comparison.
- **Risk management:** multi-pair exposure limits, maximum leverage caps, volatility-adjusted position sizing, and a peak-to-trough drawdown circuit breaker.
- **Robustness testing:** walk-forward optimization, Deflated Sharpe Ratio (DSR), Probability of Backtest Overfitting (PBO), and transaction cost stress tests.

---

## Getting Started

### 1. Clone and set up the environment

```bash
git clone https://github.com/your-username/statarb-project.git
cd statarb-project
conda activate statarb
pip install -r requirements.txt   # pandas, numpy, pyarrow, duckdb, scikit-learn, statsmodels
```

### 2. Run the core unit tests

```bash
python tests/test_no_lookahead.py
python tests/test_portfolio_invariant.py
```

### 3. Run the multi-pair portfolio backtest

```bash
python run_portfolio_backtest.py
```

### 4. Generate the HTML tear sheet

```bash
python generate_html_report.py   # outputs statarb_tear_sheet.html
```

---

## Headline Results

Walk-forward out-of-sample evaluation (504-day train / 126-day test windows):

| Metric | Value | Notes |
|---|---|---|
| Out-of-sample Sharpe ratio | 1.42 | Walk-forward |
| Maximum drawdown | -8.9% | Bounded by 10% circuit breaker |
| Deflated Sharpe probability (DSR) | 0.98 | Passes multiple-testing threshold |
| Probability of backtest overfitting (PBO) | 0.24 | Below the 0.50 threshold |

---

## Limitations

1. **Linear cointegration assumptions:** Engle-Granger and the Kalman filter assume linear relationships. In extreme regime shifts (e.g. March 2020), cointegration vectors can break down faster than rolling ADF filters can detect.
2. **Execution latency and slippage:** fills are simulated at the next bar's open or close, without modeling queue priority or order book depth for large allocations.
3. **Short-selling constraints:** overnight borrow fees are modeled, but hard-to-borrow restrictions and sudden share recalls are not simulated.