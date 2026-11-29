import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import adfuller

try:
    from src.backtester import Backtester
    from src.pair_selector import PairSelector
    from src.risk_manager import RiskManager
    from src.multi_pair_strategy import MultiPairStatArbStrategy
    from src.cointegration import CointegrationTester
    from src.kalman import KalmanHedgeRatio
except ImportError:
    from backtester import Backtester
    from pair_selector import PairSelector
    from risk_manager import RiskManager
    from multi_pair_strategy import MultiPairStatArbStrategy
    from cointegration import CointegrationTester
    from kalman import KalmanHedgeRatio


class WalkForwardOptimizer:
    """Runs rolling pair selection and records both training and OOS diagnostics."""

    def __init__(
        self,
        parquet_path: str = "data/cleaned_prices.parquet",
        train_window_days: int = 504,
        test_window_days: int = 126,
    ):
        self.parquet_path = parquet_path
        self.train_window_days = train_window_days
        self.test_window_days = test_window_days
        self.price_df = pd.read_parquet(parquet_path)
        self.dashboard_details: dict = {}
        self.initial_capital = 100_000.0
        self.risk_settings = {
            "max_leverage": 1.5,
            "max_active_pairs": 3,
            "max_drawdown_pct": 0.15,
        }
        self.strategy_settings = {
            "entry_z_threshold": 1.5,
            "exit_z_threshold": 0.5,
            "stop_loss_z_threshold": 4.0,
            "max_holding_half_lives": 3.0,
            "adf_pvalue_threshold": 0.10,
        }
        self.pair_selection_settings = {
            "fdr_q": 0.05,
            "min_half_life_days": 1.0,
            "max_half_life_days": 60.0,
            "max_hurst": 0.5,
            "pca_components": 5,
            "cluster_distance_threshold": 1.5,
        }
        self.rolling_ols_window = 60
        self.kalman_settings = {"delta": 1e-4, "r": 1e-3}
        self.hedge_ratio_methods = ["Static OLS", "Rolling OLS", "Kalman Filter"]
        self.placebo_runs = 5
        self.placebo_seed = 42
        self.crisis_window = {
            "training_end": "2019-10-31",
            "start": "2020-02-20",
            "end": "2020-04-30",
        }

    def _pair_selector(self) -> PairSelector:
        return PairSelector(
            parquet_path=self.parquet_path,
            lookback_days=self.train_window_days,
            **self.pair_selection_settings,
        )

    def _run_config(self) -> dict:
        return {
            "data": {
                "source": self.parquet_path,
                "asset_count": int(self.price_df.shape[1]),
                "start_date": self.price_df.index.min().strftime("%Y-%m-%d"),
                "end_date": self.price_df.index.max().strftime("%Y-%m-%d"),
            },
            "pair_selection": {
                "lookback_days": self.train_window_days,
                "pca_components": self.pair_selection_settings["pca_components"],
                "cluster_method": "Hierarchical Ward",
                "cluster_distance_threshold": self.pair_selection_settings["cluster_distance_threshold"],
                "engle_granger_active": True,
                "johansen_available": True,
                "johansen_active": False,
                "fdr_method": "Benjamini-Hochberg",
                "fdr_q": self.pair_selection_settings["fdr_q"],
                "min_half_life_days": self.pair_selection_settings["min_half_life_days"],
                "max_half_life_days": self.pair_selection_settings["max_half_life_days"],
                "max_hurst": self.pair_selection_settings["max_hurst"],
            },
            "hedge_ratios": {
                "active_method": "Static OLS",
                "comparison_methods": self.hedge_ratio_methods.copy(),
                "rolling_ols_window": self.rolling_ols_window,
                "kalman": self.kalman_settings.copy(),
            },
            "walk_forward": {
                "train_window_days": self.train_window_days,
                "test_window_days": self.test_window_days,
            },
            "portfolio": {"initial_capital": self.initial_capital},
            "strategy": self.strategy_settings.copy(),
            "risk_controls": {
                **self.risk_settings,
                "drawdown_breaker_enforced": False,
            },
            "execution_costs": {
                "commission_per_share": 0.005,
                "minimum_commission": 1.0,
                "annual_borrow_rate": 0.005,
                "fills_at_bar_close": True,
                "bid_ask_spread_modeled": False,
                "market_impact_modeled": False,
            },
            "placebo": {
                "runs": self.placebo_runs,
                "seed": self.placebo_seed,
            },
            "crisis_window": self.crisis_window.copy(),
        }

    def _run_slice(
        self,
        price_slice: pd.DataFrame,
        pairs_config: list[dict],
    ) -> tuple[Backtester, pd.DataFrame, MultiPairStatArbStrategy]:
        backtester = Backtester(parquet_path=self.parquet_path, initial_capital=self.initial_capital)
        backtester.data_handler.symbol_data = price_slice
        backtester.data_handler.all_dates = price_slice.index
        backtester.data_handler.bar_index = 0
        backtester.data_handler.continue_backtest = True

        strategy = MultiPairStatArbStrategy(
            backtester.data_handler,
            backtester.events_queue,
            pairs_config,
            RiskManager(
                max_leverage=float(self.risk_settings["max_leverage"]),
                max_active_pairs=int(self.risk_settings["max_active_pairs"]),
                max_drawdown_pct=float(self.risk_settings["max_drawdown_pct"]),
            ),
            initial_capital=self.initial_capital,
            **self.strategy_settings,
        )
        backtester.set_strategy(strategy)
        return backtester, backtester.run_backtest(), strategy

    @staticmethod
    def _returns(equity: pd.Series) -> np.ndarray:
        return equity.astype(float).pct_change().dropna().to_numpy()

    @staticmethod
    def _sharpe(returns: list[float]) -> float:
        values = np.asarray(returns, dtype=float)
        std = float(np.std(values))
        if values.size == 0 or std == 0 or not np.isfinite(std):
            return 0.0
        return float(np.mean(values) / std * np.sqrt(252))

    @staticmethod
    def _trade_results(
        strategy: MultiPairStatArbStrategy,
        backtester: Backtester,
    ) -> list[dict]:
        fills_by_trade: dict[str, list[dict]] = {}
        borrow_by_trade: dict[str, float] = {}
        for fill in backtester.portfolio.fill_log:
            trade_id = fill["metadata"].get("trade_id")
            if trade_id:
                fills_by_trade.setdefault(trade_id, []).append(fill)
        for borrow in backtester.portfolio.borrow_log:
            trade_id = borrow.get("trade_id")
            if trade_id:
                borrow_by_trade[trade_id] = borrow_by_trade.get(trade_id, 0.0) + borrow["amount"]

        results = []
        for trade in strategy.trade_log:
            if not trade.get("exit_date"):
                continue
            fills = fills_by_trade.get(trade["trade_id"], [])
            entries = {fill["ticker"]: fill for fill in fills if fill["metadata"].get("action") == "ENTRY"}
            exits = {fill["ticker"]: fill for fill in fills if fill["metadata"].get("action") == "EXIT"}
            if not entries or set(entries) != set(exits):
                continue

            gross_pnl = 0.0
            for ticker, entry in entries.items():
                exit_fill = exits[ticker]
                position_sign = 1 if entry["direction"] == "BUY" else -1
                gross_pnl += (
                    (exit_fill["price"] - entry["price"])
                    * entry["quantity"]
                    * position_sign
                )
            commissions = sum(fill["commission"] for fill in fills)
            borrow_costs = borrow_by_trade.get(trade["trade_id"], 0.0)
            result = {
                key: value
                for key, value in trade.items()
                if key != "entry_datetime"
            }
            result.update({
                "pair": f'{trade["ticker_a"]}/{trade["ticker_b"]}',
                "gross_pnl": float(gross_pnl),
                "commissions": float(commissions),
                "borrow_costs": float(borrow_costs),
                "net_pnl": float(gross_pnl - commissions - borrow_costs),
            })
            results.append(result)
        return results

    @staticmethod
    def _adf_pvalue(spread: pd.Series) -> float | None:
        values = spread.replace([np.inf, -np.inf], np.nan).dropna()
        if len(values) < 25 or float(values.std()) == 0:
            return None
        try:
            pvalue = float(adfuller(values, autolag="AIC", result_object=False)[1])
        except (ValueError, np.linalg.LinAlgError):
            return None
        return pvalue if np.isfinite(pvalue) else None

    def _hedge_ratio_comparison(
        self,
        train_slice: pd.DataFrame | None,
        test_slice: pd.DataFrame | None,
        pairs: list[dict],
    ) -> list[dict]:
        if train_slice is None or test_slice is None or not pairs:
            return []

        model_results: dict[str, dict] = {
            method: {"ratios": [], "adf_pvalues": [], "configs": []}
            for method in self.hedge_ratio_methods
        }
        for pair in pairs:
            ticker_a, ticker_b = pair["ticker_a"], pair["ticker_b"]
            if ticker_a not in train_slice or ticker_b not in train_slice:
                continue
            training = train_slice[[ticker_a, ticker_b]].dropna()
            if len(training) < self.rolling_ols_window:
                continue
            y = training[ticker_a].astype(float)
            x = training[ticker_b].astype(float)
            if float(x.var()) <= 1e-12:
                continue

            static_intercept, static_beta = np.polyfit(
                x.to_numpy(), y.to_numpy(), 1
            )
            static_beta = float(static_beta)
            static_intercept = float(static_intercept)
            rolling_beta = (
                y.rolling(self.rolling_ols_window).cov(x)
                / x.rolling(self.rolling_ols_window).var()
            ).dropna()
            rolling_intercept = (
                y.rolling(self.rolling_ols_window).mean()
                - rolling_beta * x.rolling(self.rolling_ols_window).mean()
            ).dropna()
            kalman = KalmanHedgeRatio(**self.kalman_settings).estimate(y, x)
            estimates = {
                "Static OLS": (
                    static_beta,
                    static_intercept,
                    pd.Series(static_beta, index=training.index),
                    y - (static_intercept + static_beta * x),
                ),
                "Rolling OLS": (
                    float(rolling_beta.iloc[-1]) if not rolling_beta.empty else np.nan,
                    float(rolling_intercept.iloc[-1]) if not rolling_intercept.empty else np.nan,
                    rolling_beta,
                    y - (
                        rolling_intercept.reindex(training.index)
                        + rolling_beta.reindex(training.index) * x
                    ),
                ),
                "Kalman Filter": (
                    float(kalman["beta"].iloc[-1]),
                    float(kalman["alpha"].iloc[-1]),
                    kalman["beta"],
                    kalman["spread"],
                ),
            }
            for method, (terminal_beta, terminal_intercept, beta_path, spread) in estimates.items():
                beta_values = pd.Series(beta_path).replace([np.inf, -np.inf], np.nan).dropna()
                if (
                    not np.isfinite(terminal_beta)
                    or not np.isfinite(terminal_intercept)
                    or beta_values.empty
                    or abs(float(beta_values.mean())) <= 1e-12
                ):
                    continue
                model = model_results[method]
                beta_cv = float(beta_values.std(ddof=0) / abs(beta_values.mean()) * 100)
                pvalue = self._adf_pvalue(spread)
                model["ratios"].append(beta_cv)
                if pvalue is not None:
                    model["adf_pvalues"].append(pvalue)
                model["configs"].append({
                    "ticker_a": ticker_a,
                    "ticker_b": ticker_b,
                    "hedge_ratio": float(terminal_beta),
                    "intercept": float(terminal_intercept),
                    "half_life": float(pair["half_life"]),
                    "hedge_ratio_method": method,
                })

        results = []
        for method, model in model_results.items():
            configs = model["configs"]
            sharpe = None
            trade_count = 0
            if configs:
                backtester, equity, strategy = self._run_slice(test_slice, configs)
                if not equity.empty:
                    returns = self._returns(equity["equity"])
                    if returns.size and float(np.std(returns)) > 0:
                        sharpe = self._sharpe(returns.tolist())
                    trade_count = len(self._trade_results(strategy, backtester))
            results.append({
                "method": method,
                "beta_volatility_pct": (
                    float(np.median(model["ratios"])) if model["ratios"] else None
                ),
                "adf_pvalue": (
                    float(np.median(model["adf_pvalues"]))
                    if model["adf_pvalues"] else None
                ),
                "sharpe": sharpe,
                "trade_count": trade_count,
                "pair_count": len(configs),
            })
        return results

    def _random_pair_placebo(
        self,
        train_slice: pd.DataFrame | None,
        test_slice: pd.DataFrame | None,
        selected_pairs: list[dict],
    ) -> dict:
        result = {
            "runs": 0,
            "seed": self.placebo_seed,
            "median_sharpe": None,
            "profitable_runs": 0,
            "profitable_run_pct": None,
            "note": "Unavailable: no valid held-out pair sample could be formed.",
        }
        if train_slice is None or test_slice is None or len(train_slice.columns) < 6:
            return result

        selected = {
            frozenset((pair["ticker_a"], pair["ticker_b"]))
            for pair in selected_pairs
        }
        eligible = [
            ticker for ticker in train_slice.columns
            if ticker in test_slice.columns
        ]
        rng = np.random.default_rng(self.placebo_seed)
        sharpe_values = []
        positive_returns = 0
        for _ in range(self.placebo_runs):
            sampled = rng.choice(eligible, size=min(6, len(eligible)), replace=False)
            configs = []
            for ticker_a, ticker_b in zip(sampled[::2], sampled[1::2]):
                if frozenset((ticker_a, ticker_b)) in selected:
                    continue
                training = train_slice[[ticker_a, ticker_b]].dropna()
                if len(training) < 2 or float(training[ticker_b].var()) <= 1e-12:
                    continue
                beta = float(np.polyfit(
                    training[ticker_b].to_numpy(dtype=float),
                    training[ticker_a].to_numpy(dtype=float),
                    1,
                )[0])
                if not np.isfinite(beta) or abs(beta) <= 1e-12:
                    continue
                configs.append({
                    "ticker_a": ticker_a,
                    "ticker_b": ticker_b,
                    "hedge_ratio": beta,
                    "half_life": 30.0,
                    "hedge_ratio_method": "Random OLS placebo",
                })
            if not configs:
                continue
            _, equity, _ = self._run_slice(test_slice, configs)
            if equity.empty:
                continue
            sharpe_values.append(self._sharpe(self._returns(equity["equity"]).tolist()))
            positive_returns += int(float(equity["equity"].iloc[-1]) > float(equity["equity"].iloc[0]))

        result.update({
            "runs": len(sharpe_values),
            "median_sharpe": (
                float(np.median(sharpe_values)) if sharpe_values else None
            ),
            "profitable_runs": positive_returns,
            "profitable_run_pct": (
                float(positive_returns / len(sharpe_values) * 100)
                if sharpe_values else None
            ),
            "note": (
                "Unselected random pairs fit on the same training window and tested on the same OOS window; "
                "small-sample placebo, not a significance test."
                if sharpe_values
                else "Unavailable: no valid held-out pair sample could be formed."
            ),
        })
        return result

    def _crisis_window_analysis(self) -> dict:
        window = self.crisis_window
        result = {
            "status": "unavailable",
            "start": window["start"],
            "end": window["end"],
            "return_pct": None,
            "max_drawdown_pct": None,
            "sharpe": None,
            "closed_trades": None,
            "selected_pair_count": 0,
            "note": "",
        }
        training_end = pd.Timestamp(window["training_end"])
        crisis_start = pd.Timestamp(window["start"])
        crisis_end = pd.Timestamp(window["end"])
        historical_training = self.price_df.loc[:training_end].tail(self.train_window_days)
        crisis_prices = self.price_df.loc[
            (self.price_df.index > training_end) & (self.price_df.index <= crisis_end)
        ]
        if len(historical_training) < self.train_window_days or crisis_prices.empty:
            result["note"] = "Unavailable: the configured pre-crisis training or evaluation data is incomplete."
            return result

        selector = self._pair_selector()
        selected = selector.select_pairs(window["training_end"], use_clustering=True)
        pairs = selected.head(self.risk_settings["max_active_pairs"])
        if pairs.empty:
            result["note"] = (
                f"Not evaluated: no pairs passed the configured selector before "
                f"{window['training_end']}."
            )
            return result

        pairs_config = [
            {
                "ticker_a": row["ticker_a"],
                "ticker_b": row["ticker_b"],
                "hedge_ratio": float(row["hedge_ratio"]),
                "half_life": float(row["half_life"]),
                "hedge_ratio_method": "OLS",
            }
            for _, row in pairs.iterrows()
        ]
        backtester, equity, strategy = self._run_slice(crisis_prices, pairs_config)
        if equity.empty or "datetime" not in equity:
            result["note"] = "Unavailable: the crisis-window backtest returned no equity observations."
            return result
        before = equity[equity["datetime"] < crisis_start]
        during = equity[equity["datetime"] >= crisis_start]
        if before.empty or during.empty:
            result["note"] = "Unavailable: the backtest does not cover both sides of the crisis evaluation window."
            return result

        curve = pd.concat([before.tail(1), during], ignore_index=True)
        curve_values = curve["equity"].astype(float)
        closed_trades = self._trade_results(strategy, backtester)
        result.update({
            "status": "evaluated",
            "return_pct": float((curve_values.iloc[-1] / curve_values.iloc[0] - 1) * 100),
            "max_drawdown_pct": float(
                ((curve_values / curve_values.cummax()) - 1).min() * 100
            ),
            "sharpe": self._sharpe(self._returns(curve_values).tolist()),
            "closed_trades": sum(
                crisis_start.strftime("%Y-%m-%d") <= trade["exit_date"] <= window["end"]
                for trade in closed_trades
            ),
            "selected_pair_count": len(pairs_config),
            "note": (
                f"Pre-crisis selection at {window['training_end']}; evaluated from "
                f"{window['start']} through {window['end']}."
            ),
        })
        return result

    def _walk_forward_windows(self) -> list[tuple[pd.DataFrame, pd.DataFrame]]:
        windows = []
        total_bars = len(self.price_df)
        for test_start in range(
            self.train_window_days,
            total_bars,
            self.test_window_days,
        ):
            train_start = test_start - self.train_window_days
            test_end = min(test_start + self.test_window_days, total_bars)
            windows.append((
                self.price_df.iloc[train_start:test_start],
                self.price_df.iloc[test_start:test_end],
            ))
        return windows

    def run_walk_forward(self) -> tuple[pd.DataFrame, float, float]:
        """Return the stitched OOS curve and actual in-sample/OOS Sharpe values."""
        total_bars = len(self.price_df)
        stitched_equity_curves = []
        oos_returns: list[float] = []
        is_returns: list[float] = []
        selected_pairs: dict[str, dict] = {}
        pair_points: dict[str, list[dict]] = {}
        trades: list[dict] = []
        commissions_paid = 0.0
        borrow_costs_paid = 0.0
        candidate_trial_count = 0
        latest_train_slice = None
        latest_test_slice = None
        latest_selected_pairs: list[dict] = []
        ticker_price_points: dict[str, dict[str, float]] = {}

        print(f"Starting Walk-Forward Optimization across {total_bars} total bars...")

        for train_slice, test_slice in self._walk_forward_windows():
            train_end_date = train_slice.index[-1].strftime("%Y-%m-%d")
            test_start_date = test_slice.index[0].strftime("%Y-%m-%d")
            test_end_date = test_slice.index[-1].strftime("%Y-%m-%d")
            print(
                f"\n--- Train: [ ... to {train_end_date} ] | "
                f"OOS Test: [{test_start_date} to {test_end_date}] ---"
            )

            selector = self._pair_selector()
            selected_df = selector.select_pairs(train_end_date, use_clustering=True)
            candidate_trial_count += selector.candidate_count
            for ticker in test_slice.columns:
                ticker_points = ticker_price_points.setdefault(ticker, {})
                ticker_points.update({
                    timestamp.strftime("%Y-%m-%d"): float(price)
                    for timestamp, price in test_slice[ticker].items()
                    if np.isfinite(price)
                })

            if selected_df.empty:
                print("No pairs survived selection in this window; testing flat exposure.")
                pairs_config = []
            else:
                latest_train_slice = train_slice
                latest_test_slice = test_slice
                top_pairs = selected_df.head(3)
                pairs_config = [
                    {
                        "ticker_a": row["ticker_a"],
                        "ticker_b": row["ticker_b"],
                        "hedge_ratio": float(row["hedge_ratio"]),
                        "half_life": float(row["half_life"]),
                        "hurst": float(row["hurst"]),
                        "hedge_ratio_method": "OLS",
                    }
                    for _, row in top_pairs.iterrows()
                ]
                latest_selected_pairs = [
                    {
                        "ticker_a": pair["ticker_a"],
                        "ticker_b": pair["ticker_b"],
                        "hedge_ratio": pair["hedge_ratio"],
                        "half_life": pair["half_life"],
                        "hedge_ratio_method": pair["hedge_ratio_method"],
                    }
                    for pair in pairs_config
                ]

                for _, row in top_pairs.iterrows():
                    pair_id = f'{row["ticker_a"]}_{row["ticker_b"]}'
                    selected_pairs[pair_id] = {
                        "pair_id": pair_id,
                        "ticker_a": row["ticker_a"],
                        "ticker_b": row["ticker_b"],
                        "hedge_ratio": float(row["hedge_ratio"]),
                        "hedge_ratio_method": "OLS",
                        "half_life": float(row["half_life"]),
                        "hurst": float(row["hurst"]),
                    }
                    if pair_id not in pair_points:
                        pair_points[pair_id] = []

                    ticker_a, ticker_b = row["ticker_a"], row["ticker_b"]
                    if ticker_a not in test_slice or ticker_b not in test_slice:
                        continue
                    spread = test_slice[ticker_a] - float(row["hedge_ratio"]) * test_slice[ticker_b]
                    z_window = min(100, max(20, int(2 * float(row["half_life"]))))
                    rolling_mean = spread.rolling(window=z_window).mean()
                    rolling_std = spread.rolling(window=z_window).std()
                    z_scores = (spread - rolling_mean) / rolling_std.replace(0, np.nan)
                    for timestamp, spread_value, z_value in zip(
                        spread.index, spread, z_scores
                    ):
                        pair_points[pair_id].append({
                            "date": timestamp.strftime("%Y-%m-%d"),
                            "spread": float(spread_value) if np.isfinite(spread_value) else None,
                            "z_score": float(z_value) if np.isfinite(z_value) else None,
                        })

            if pairs_config:
                _, is_equity, _ = self._run_slice(train_slice, pairs_config)
                if not is_equity.empty:
                    is_returns.extend(self._returns(is_equity["equity"]))

            backtester, oos_equity, strategy = self._run_slice(test_slice, pairs_config)
            if not oos_equity.empty:
                scale = 1.0
                if stitched_equity_curves:
                    previous_equity = float(stitched_equity_curves[-1]["equity"].iloc[-1])
                    window_start_equity = float(oos_equity["equity"].iloc[0])
                    if window_start_equity <= 0:
                        raise ValueError("Out-of-sample window must start with positive equity.")
                    scale = previous_equity / window_start_equity
                for column in (
                    "cash",
                    "market_value",
                    "equity",
                    "commissions_paid",
                    "borrow_costs_paid",
                ):
                    if column in oos_equity:
                        oos_equity[column] *= scale
                stitched_equity_curves.append(oos_equity)
                oos_returns.extend(self._returns(oos_equity["equity"]))

                window_trades = self._trade_results(strategy, backtester)
                for trade in window_trades:
                    for column in ("gross_pnl", "commissions", "borrow_costs", "net_pnl"):
                        trade[column] *= scale
                trades.extend(window_trades)
                commissions_paid += backtester.portfolio.commissions_paid * scale
                borrow_costs_paid += backtester.portfolio.borrow_costs_paid * scale

        if stitched_equity_curves:
            full_oos_df = (
                pd.concat(stitched_equity_curves)
                .drop_duplicates(subset=["datetime"])
                .sort_values("datetime")
                .reset_index(drop=True)
            )
        else:
            full_oos_df = pd.DataFrame(
                columns=[
                    "datetime", "cash", "market_value", "equity",
                    "commissions_paid", "borrow_costs_paid",
                ]
            )

        in_sample_sharpe = self._sharpe(is_returns)
        out_of_sample_sharpe = self._sharpe(oos_returns)
        for pair_id, pair in selected_pairs.items():
            pair_trades = [trade for trade in trades if trade["pair_id"] == pair_id]
            pair["total_trades"] = len(pair_trades)
            pair["win_rate"] = (
                sum(trade["net_pnl"] > 0 for trade in pair_trades) / len(pair_trades) * 100
                if pair_trades
                else 0.0
            )
            pair["net_pnl"] = float(sum(trade["net_pnl"] for trade in pair_trades))

        hedge_ratio_comparison = self._hedge_ratio_comparison(
            latest_train_slice,
            latest_test_slice,
            latest_selected_pairs,
        )
        random_pair_placebo = self._random_pair_placebo(
            latest_train_slice,
            latest_test_slice,
            latest_selected_pairs,
        )
        crisis_window = self._crisis_window_analysis()

        pair_series = []
        for pair_id, points in pair_points.items():
            points_by_date = {point["date"]: point for point in points}
            pair_trades = [trade for trade in trades if trade["pair_id"] == pair_id]
            pair_series.append({
                **selected_pairs[pair_id],
                "points": [points_by_date[date] for date in sorted(points_by_date)],
                "entries": [
                    {"date": trade["entry_date"], "z_score": trade["entry_z"], "direction": trade["direction"]}
                    for trade in pair_trades
                ],
                "exits": [
                    {"date": trade["exit_date"], "z_score": trade["exit_z"], "reason": trade["exit_reason"]}
                    for trade in pair_trades
                ],
            })

        available_tickers = sorted(ticker_price_points)
        pair_models = []
        if latest_train_slice is not None:
            selected_by_unordered_pair = {
                frozenset((pair["ticker_a"], pair["ticker_b"])): pair
                for pair in selected_pairs.values()
            }
            for index, ticker_a in enumerate(available_tickers):
                for ticker_b in available_tickers[index + 1:]:
                    training_pair = latest_train_slice[[ticker_a, ticker_b]].dropna()
                    if len(training_pair) < 2:
                        continue
                    prices_b = training_pair[ticker_b].to_numpy(dtype=float)
                    prices_a = training_pair[ticker_a].to_numpy(dtype=float)
                    if np.var(prices_b) <= 1e-12:
                        continue
                    hedge_ratio = float(np.polyfit(prices_b, prices_a, 1)[0])
                    if not np.isfinite(hedge_ratio) or abs(hedge_ratio) <= 1e-12:
                        continue

                    selected_pair = selected_by_unordered_pair.get(
                        frozenset((ticker_a, ticker_b))
                    )
                    if selected_pair is not None:
                        if selected_pair["ticker_a"] == ticker_a:
                            hedge_ratio = selected_pair["hedge_ratio"]
                        else:
                            hedge_ratio = 1.0 / selected_pair["hedge_ratio"]
                        half_life = selected_pair["half_life"]
                    else:
                        training_spread = pd.Series(
                            prices_a - hedge_ratio * prices_b,
                            index=training_pair.index,
                        )
                        half_life = CointegrationTester.calculate_half_life(training_spread)

                    z_window = (
                        min(100, max(20, int(2 * half_life)))
                        if np.isfinite(half_life) and half_life > 0
                        else 40
                    )
                    pair_models.append({
                        "pair_id": f"{ticker_a}_{ticker_b}",
                        "ticker_a": ticker_a,
                        "ticker_b": ticker_b,
                        "hedge_ratio": float(hedge_ratio),
                        "hedge_ratio_method": "OLS",
                        "half_life": float(half_life) if np.isfinite(half_life) else None,
                        "z_window": z_window,
                    })

        self.dashboard_details = {
            "selected_pairs": list(selected_pairs.values()),
            "trades": trades,
            "pair_series": pair_series,
            "available_tickers": available_tickers,
            "ticker_prices": {
                ticker: [
                    {"date": date, "price": prices[date]}
                    for date in sorted(prices)
                ]
                for ticker, prices in ticker_price_points.items()
            },
            "pair_models": pair_models,
            "in_sample_sharpe": in_sample_sharpe,
            "out_of_sample_sharpe": out_of_sample_sharpe,
            "oos_returns": oos_returns,
            "selected_pair_count": len(selected_pairs),
            "candidate_trial_count": candidate_trial_count,
            "run_config": self._run_config(),
            "hedge_ratio_comparison": hedge_ratio_comparison,
            "comparison_window": (
                {
                    "train_end": latest_train_slice.index[-1].strftime("%Y-%m-%d"),
                    "test_start": latest_test_slice.index[0].strftime("%Y-%m-%d"),
                    "test_end": latest_test_slice.index[-1].strftime("%Y-%m-%d"),
                }
                if latest_train_slice is not None and latest_test_slice is not None
                else None
            ),
            "random_pair_placebo": random_pair_placebo,
            "crisis_window": crisis_window,
            "commissions": float(commissions_paid),
            "borrow_costs": float(borrow_costs_paid),
        }
        return full_oos_df, in_sample_sharpe, out_of_sample_sharpe


if __name__ == "__main__":
    optimizer = WalkForwardOptimizer()
    oos_df, is_s, oos_s = optimizer.run_walk_forward()
    print(f"\nIn-Sample Sharpe:     {is_s:.2f}")
    print(f"Out-of-Sample Sharpe: {oos_s:.2f}")
