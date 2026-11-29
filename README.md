# statarb: Event-Driven Statistical Arbitrage Trading Platform

An event-driven backtesting and quantitative research framework in Python 3.11, built to prevent lookahead bias and to model commissions and short-selling borrow fees.

---

## Project Structure

```
statarb-project/
├── .github/workflows/                # CI and scheduled refresh workflows
├── data/                            # Parquet historical price databases
├── src/                             # Core quantitative and event-driven modules
│   ├── data_updater.py               # Incremental, point-in-time price refresh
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

Runs the full test suite, the master validation pipeline, and the multi-pair portfolio backtest, then generates the interactive HTML dashboard (`statarb_tear_sheet.html`):

```bash
bash run_all.sh
```

To serve the dashboard locally, regenerate it and start the web server from the project root:

```bash
python generate_html_report.py
python -m http.server 8000
```

Open `http://localhost:8000/` for the dashboard. It is also available at `http://localhost:8000/statarb_tear_sheet.html`.
The generated pair analytics, trade blotter, spread chart, and robustness data are served from `http://localhost:8000/dashboard_data.json`.
In the spread chart, choose any two available tickers to explore their OOS spread and rolling z-score. The OLS hedge ratio is estimated from the latest training window; this selector does not rerun the backtest, and trade markers appear only for pairs with executed OOS trades.
The dashboard separates Overview, Performance, and Methodology views. Performance includes pair/date/direction/exit filters and 21-observation return/drawdown diagnostics. Methodology is populated from the run configuration and identifies which research stages are active versus available but inactive.

## Incremental and Scheduled Refresh

The updater reads the existing cleaned-price index, requests only the dates after its latest bar through today, and appends adjusted close prices in the existing ticker order. It drops duplicate dates, preserves the original index precision, and does not backfill missing historical values. If the file is current or the provider has no new trading bars, it leaves the dataset unchanged.

Run just the updater, or refresh data, run the lookahead/invariant checks, rerun the backtests, and regenerate both dashboard pages:

```bash
python src/data_updater.py
bash run_all.sh --update-data
```

Walk-forward tests now cover the final partial test window and record flat-exposure periods when no pairs qualify, so the OOS curve and dashboard extend through the latest available bar. The weekday GitHub Actions workflow runs the updater and both safeguards before refreshing and committing changed data/report artifacts. Its scheduled run is at 22:30 UTC on weekdays; it can also be started manually from the Actions tab.

For WSL2, add this exact line to `crontab -e` to run the same full refresh at 18:00 in the WSL local timezone on weekdays:

```cron
0 18 * * 1-5 cd /home/Krishnam/statarb && /bin/bash ./run_all.sh --update-data >> /home/Krishnam/statarb/daily_update.log 2>&1
```

If the Python dependencies are installed in a virtual environment, set `PYTHON` to that environment's interpreter in the cron command.

---

## Performance Results

Performance metrics and pair-level analytics are calculated from the local cleaned-price dataset each time the report is generated; no headline results are hard-coded. The dashboard compares static OLS, 60-day rolling OLS, and Kalman hedge-ratio paths on the latest selected training window. The corresponding test-window Sharpe holds each model's terminal beta and intercept fixed; these comparisons do not represent fully dynamic live hedge execution. Five seeded random-pair portfolios provide a small placebo summary, not a significance test. Crisis-window results are shown only when the configured pre-crisis selector produces pairs. PBO remains unavailable unless independent candidate-strategy return streams are produced. The 15% drawdown threshold is configured but its circuit breaker is not currently enforced by the backtest. See `statarb_tear_sheet.html` and `dashboard_data.json` for the latest run.

---

## Limitations

1. **Linear cointegration assumptions:** Engle-Granger and the Kalman filter assume linear relationships. During extreme market dislocations (e.g. March 2020), cointegration vectors can break down faster than rolling ADF filters can detect.
2. **Execution latency and slippage:** fills are simulated at the signal bar's close. Bid/ask spread, market impact, queue priority, and order book depth are not modeled.
3. **Short-selling constraints:** overnight borrow fees are modeled at a flat annual rate, but hard-to-borrow restrictions and sudden share recalls are not simulated.