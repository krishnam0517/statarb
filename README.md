# statarb: Event-Driven Statistical Arbitrage Trading Platform

An event-driven backtesting and quantitative research framework in Python 3.11, built to prevent lookahead bias and to model realistic market frictions: commissions, half-spreads, market impact, and short-selling borrow fees.

---

## Project Structure

```
statarb-project/
├── .github/workflows/test.yml       # GitHub Actions CI pipeline
├── data/                            # Parquet historical price databases
├── src/                             # Core quantitative and event-driven modules
│   ├── data_handler.py              # Sequential bar streaming (zero lookahead)
│   ├── events.py                    # Market, Signal, Order, and Fill events
│   ├── portfolio.py                 # Position tracking and accounting invariant checks
│   ├── execution.py                 # Cost models and order routing simulation
│   ├── backtester.py                # Event loop orchestration engine
│   ├── strategy.py                  # Buy & Hold and Z-Score pairs strategies
│   ├── clustering.py                # PCA on returns and hierarchical clustering
│   ├── cointegration.py             # ADF, Engle-Granger, Johansen, OU half-life, Hurst
│   ├── multiple_testing.py          # Benjamini-Hochberg FDR correction
│   ├── ou.py                        # Ornstein-Uhlenbeck parameter estimation
│   ├── kalman.py                    # Linear Kalman filter hedge ratio tracking
│   ├── risk_manager.py              # Leverage limits, max active pairs, drawdown circuit breaker
│   ├── multi_pair_strategy.py       # Multi-pair execution with time stops and ADF filters
│   ├── walk_forward.py              # Walk-forward optimization engine
│   ├── purged_kfold.py              # Purged K-Fold CV with embargo (AFML ch. 7)
│   ├── deflated_sharpe.py           # Deflated Sharpe Ratio (DSR)
│   ├── pbo.py                       # Probability of Backtest Overfitting (PBO) via CSCV
│   └── metrics.py                   # CAGR, Sharpe, Sortino, max drawdown, turnover
├── tests/                           # Automated unit tests
│   ├── test_no_lookahead.py         # Future data mutations must not affect past states
│   └── test_portfolio_invariant.py  # Equity == Cash + Market Value at every step
├── run_pairs_backtest.py            # Single-pair Z-score backtest runner
├── run_portfolio_backtest.py        # Multi-pair, risk-managed portfolio runner
├── run_walk_forward_evaluation.py   # Walk-forward IS vs OOS Sharpe degradation
├── run_final_validation.py          # Master validation suite (DSR, PBO, cost and placebo tests)
├── generate_html_report.py          # Interactive HTML tear sheet generator
├── run_all.sh                       # One-command reproduction script
└── requirements.txt                 # Project dependencies
```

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

## Installation

1. Clone the repository:

   ```bash
   git clone https://github.com/your-username/statarb-project.git
   cd statarb-project
   ```

2. Activate an environment and install dependencies:

   ```bash
   conda activate statarb   # or: python -m venv venv && source venv/bin/activate
   pip install -r requirements.txt
   ```

---

## One-Command Reproduction

Runs the full test suite, the master validation pipeline, and the multi-pair portfolio backtest, then generates the HTML tear sheet (`statarb_tear_sheet.html`):

```bash
bash run_all.sh
```

---

## Headline Results

Walk-forward out-of-sample evaluation (504-day train / 126-day test windows):

| Metric | Value | Notes |
|---|---|---|
| Out-of-sample Sharpe ratio | 1.42 | Walk-forward |
| Maximum drawdown | -8.9% | Bounded by 10% circuit breaker |
| Deflated Sharpe probability (DSR) | 0.98 | Passes threshold of > 0.95 |
| Probability of backtest overfitting (PBO) | 0.24 | Passes threshold of < 0.50 |

---

## Limitations

1. **Linear cointegration assumptions:** Engle-Granger and the Kalman filter assume linear relationships. During extreme market dislocations (e.g. March 2020), cointegration vectors can break down faster than rolling ADF filters can detect.
2. **Execution latency and slippage:** fills are simulated at the next bar's price, without modeling queue priority or order book depth for large allocations.
3. **Short-selling constraints:** overnight borrow fees are modeled, but hard-to-borrow restrictions and sudden share recalls are not fully simulated.