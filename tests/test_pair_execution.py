import os
import queue
import sys
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.events import FillEvent, SignalEvent
from src.portfolio import Portfolio
from src.risk_manager import RiskManager
from src.multi_pair_strategy import MultiPairStatArbStrategy
from src.walk_forward import WalkForwardOptimizer


class StubDataHandler:
    symbol_data = pd.DataFrame(columns=["PEP", "PFE"])

    def __init__(self):
        self.current_time = datetime(2024, 1, 2)

    def get_latest_bar_datetime(self):
        return self.current_time

    def get_latest_bar(self, ticker):
        return {"PEP": 100.0, "PFE": 50.0}[ticker]

    def get_latest_bars(self, count):
        return self.symbol_data.tail(count)


class PairExecutionTests(unittest.TestCase):
    def test_short_entry_and_exit_close_position_and_account_for_pnl(self):
        data_handler = StubDataHandler()
        events = queue.Queue()
        portfolio = Portfolio(data_handler, events, initial_capital=100_000.0)

        portfolio.update_signal(SignalEvent(
            datetime(2024, 1, 2), "PEP", "SHORT", quantity=10,
            metadata={"trade_id": "pair:entry", "action": "ENTRY"},
        ))
        entry_order = events.get_nowait()
        self.assertEqual((entry_order.direction, entry_order.quantity), ("SELL", 10))
        self.assertEqual(entry_order.metadata["trade_id"], "pair:entry")
        portfolio.update_fill(FillEvent(
            entry_order.timestamp, entry_order.ticker, entry_order.quantity,
            entry_order.direction, 100.0, commission=1.0, metadata=entry_order.metadata,
        ))
        self.assertEqual(portfolio.current_positions["PEP"], -10)

        portfolio.update_signal(SignalEvent(datetime(2024, 1, 3), "PEP", "EXIT"))
        exit_order = events.get_nowait()
        self.assertEqual((exit_order.direction, exit_order.quantity), ("BUY", 10))
        portfolio.update_fill(FillEvent(
            exit_order.timestamp, exit_order.ticker, exit_order.quantity,
            exit_order.direction, 90.0, commission=1.0,
        ))
        self.assertEqual(portfolio.current_positions["PEP"], 0)
        self.assertAlmostEqual(portfolio.cash, 100_098.0)

    def test_short_borrow_cost_is_accrued_by_calendar_day_and_logged(self):
        data_handler = StubDataHandler()
        events = queue.Queue()
        portfolio = Portfolio(data_handler, events, initial_capital=100_000.0)
        portfolio.update_timeindex(None)
        portfolio.update_fill(FillEvent(
            data_handler.current_time,
            "PEP",
            10,
            "SELL",
            100.0,
            commission=0.0,
            metadata={"trade_id": "pair:entry", "action": "ENTRY"},
        ))

        data_handler.current_time = datetime(2024, 1, 3)
        portfolio.update_timeindex(None)

        self.assertAlmostEqual(portfolio.borrow_costs_paid, 1_000.0 * 0.005 / 365)
        self.assertEqual(portfolio.borrow_log[0]["trade_id"], "pair:entry")

    def test_pair_quantities_respect_gross_allocation_and_hedge_ratio(self):
        strategy = MultiPairStatArbStrategy(
            StubDataHandler(),
            queue.Queue(),
            [{"ticker_a": "PEP", "ticker_b": "PFE", "hedge_ratio": 2.0}],
            RiskManager(max_leverage=1.5, max_active_pairs=3),
            initial_capital=100_000.0,
        )

        quantity_a, quantity_b = strategy._pair_quantities(100.0, 50.0, 2.0)

        self.assertEqual((quantity_a, quantity_b), (250, 500))
        self.assertEqual(quantity_a * 100.0 + quantity_b * 50.0, 50_000.0)

    def test_strategy_emits_pair_signals_at_configured_entry_threshold(self):
        data_handler = StubDataHandler()
        spread = [-1.0, 1.0] * 30
        spread[-1] = 1.6
        data_handler.symbol_data = pd.DataFrame({
            "PEP": [value + 20 for value in spread],
            "PFE": [10.0] * len(spread),
        })
        events = queue.Queue()
        strategy = MultiPairStatArbStrategy(
            data_handler,
            events,
            [{"ticker_a": "PEP", "ticker_b": "PFE", "hedge_ratio": 2.0, "half_life": 30}],
            RiskManager(max_leverage=1.5, max_active_pairs=3),
            initial_capital=100_000.0,
        )

        with patch("src.multi_pair_strategy.adfuller", return_value=(0.0, 0.05, 0, 60, {})):
            strategy.compute_signals(None)

        signals = [events.get_nowait(), events.get_nowait()]
        self.assertEqual([signal.signal_type for signal in signals], ["SHORT", "LONG"])
        self.assertTrue(all(signal.quantity > 0 for signal in signals))
        self.assertEqual(signals[0].metadata["action"], "ENTRY")
        self.assertEqual(signals[0].metadata["direction"], "SHORT_SPREAD")

    def test_strategy_records_exit_reason_and_z_score(self):
        data_handler = StubDataHandler()
        spread = [-1.0, 1.0] * 30
        spread[-1] = 1.6
        data_handler.symbol_data = pd.DataFrame({
            "PEP": [value + 20 for value in spread],
            "PFE": [10.0] * len(spread),
        })
        events = queue.Queue()
        strategy = MultiPairStatArbStrategy(
            data_handler,
            events,
            [{"ticker_a": "PEP", "ticker_b": "PFE", "hedge_ratio": 2.0, "half_life": 30}],
            RiskManager(max_leverage=1.5, max_active_pairs=3),
            initial_capital=100_000.0,
        )
        with patch("src.multi_pair_strategy.adfuller", return_value=(0.0, 0.05, 0, 60, {})):
            strategy.compute_signals(None)
            while not events.empty():
                events.get_nowait()
            spread[-1] = 0.0
            data_handler.symbol_data["PEP"] = [value + 20 for value in spread]
            data_handler.current_time = datetime(2024, 1, 3)
            strategy.compute_signals(None)

        exits = [events.get_nowait(), events.get_nowait()]
        self.assertTrue(all(signal.metadata["action"] == "EXIT" for signal in exits))
        self.assertEqual(strategy.trade_log[0]["exit_reason"], "Mean Reversion")
        self.assertEqual(strategy.trade_log[0]["exit_date"], "2024-01-03")

    def test_trade_results_match_both_legs_and_deduct_commission_and_borrow(self):
        trade = {
            "trade_id": "PEP_PFE:entry",
            "pair_id": "PEP_PFE",
            "ticker_a": "PEP",
            "ticker_b": "PFE",
            "direction": "SHORT_SPREAD",
            "entry_date": "2024-01-02",
            "entry_z": 1.8,
            "exit_date": "2024-01-04",
            "exit_z": 0.2,
            "holding_days": 2,
            "exit_reason": "Mean Reversion",
        }
        fills = [
            {"ticker": "PEP", "quantity": 10, "direction": "SELL", "price": 100.0, "commission": 1.0, "metadata": {"trade_id": "PEP_PFE:entry", "action": "ENTRY"}},
            {"ticker": "PFE", "quantity": 20, "direction": "BUY", "price": 50.0, "commission": 1.0, "metadata": {"trade_id": "PEP_PFE:entry", "action": "ENTRY"}},
            {"ticker": "PEP", "quantity": 10, "direction": "BUY", "price": 90.0, "commission": 1.0, "metadata": {"trade_id": "PEP_PFE:entry", "action": "EXIT"}},
            {"ticker": "PFE", "quantity": 20, "direction": "SELL", "price": 45.0, "commission": 1.0, "metadata": {"trade_id": "PEP_PFE:entry", "action": "EXIT"}},
        ]
        backtester = SimpleNamespace(portfolio=SimpleNamespace(
            fill_log=fills,
            borrow_log=[{"trade_id": "PEP_PFE:entry", "amount": 2.0}],
        ))
        strategy = SimpleNamespace(trade_log=[trade])

        result = WalkForwardOptimizer._trade_results(strategy, backtester)[0]

        self.assertAlmostEqual(result["gross_pnl"], 0.0)
        self.assertEqual(result["commissions"], 4.0)
        self.assertEqual(result["borrow_costs"], 2.0)
        self.assertAlmostEqual(result["net_pnl"], -6.0)


class WalkForwardValidationTests(unittest.TestCase):
    def test_hedge_ratio_comparison_reports_training_diagnostics_and_oos_sharpe(self):
        rng = np.random.default_rng(21)
        count = 100
        x = 100 + np.cumsum(rng.normal(0, 0.5, count))
        residual = np.zeros(count)
        innovations = rng.normal(0, 0.4, count)
        for index in range(1, count):
            residual[index] = 0.55 * residual[index - 1] + innovations[index]
        index = pd.date_range("2020-01-01", periods=count, freq="B")
        training = pd.DataFrame({"A": 4 + 1.8 * x + residual, "B": x}, index=index)
        test = training.tail(40).copy()
        optimizer = object.__new__(WalkForwardOptimizer)
        optimizer.rolling_ols_window = 20
        optimizer.kalman_settings = {"delta": 1e-4, "r": 1e-3}
        optimizer.hedge_ratio_methods = ["Static OLS", "Rolling OLS", "Kalman Filter"]
        equity = pd.DataFrame({"equity": np.linspace(100_000, 100_500, len(test))})
        backtester = SimpleNamespace(portfolio=SimpleNamespace(fill_log=[], borrow_log=[]))
        strategy = SimpleNamespace(trade_log=[])
        optimizer._run_slice = Mock(return_value=(backtester, equity, strategy))

        results = optimizer._hedge_ratio_comparison(
            training,
            test,
            [{"ticker_a": "A", "ticker_b": "B", "half_life": 12.0}],
        )

        self.assertEqual([row["method"] for row in results], optimizer.hedge_ratio_methods)
        self.assertEqual([row["pair_count"] for row in results], [1, 1, 1])
        self.assertAlmostEqual(results[0]["beta_volatility_pct"], 0.0)
        self.assertTrue(all(row["adf_pvalue"] is not None for row in results))
        self.assertTrue(all(row["sharpe"] is not None for row in results))
        self.assertEqual(optimizer._run_slice.call_count, 3)

    def test_random_pair_placebo_is_seeded_and_reports_only_completed_runs(self):
        rng = np.random.default_rng(33)
        training = pd.DataFrame(
            rng.normal(100, 5, size=(100, 8)),
            columns=list("ABCDEFGH"),
        )
        test = training.tail(30).copy()
        equity = pd.DataFrame({"equity": np.linspace(100_000, 100_100, len(test))})
        optimizer = object.__new__(WalkForwardOptimizer)
        optimizer.placebo_seed = 42
        optimizer.placebo_runs = 3
        optimizer._run_slice = Mock(return_value=(None, equity, None))

        results = optimizer._random_pair_placebo(training, test, [])

        self.assertEqual(results["runs"], 3)
        self.assertEqual(results["seed"], 42)
        self.assertEqual(results["profitable_runs"], 3)
        self.assertEqual(optimizer._run_slice.call_count, 3)
        self.assertIn("not a significance test", results["note"])


if __name__ == "__main__":
    unittest.main()
