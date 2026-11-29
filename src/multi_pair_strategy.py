import pandas as pd
import numpy as np
import queue
from statsmodels.tsa.stattools import adfuller

try:
    from src.events import SignalEvent
    from src.risk_manager import RiskManager
except ImportError:
    from events import SignalEvent
    from risk_manager import RiskManager


class MultiPairStatArbStrategy:
    """
    Multi-pair stat-arb strategy with Z-score entry/exit, half-life time stops,
    stop losses, and rolling ADF cointegration break checks.
    """
    def __init__(
        self,
        data_handler,
        events_queue: queue.Queue,
        pairs_config: list,
        risk_manager: RiskManager,
        initial_capital: float = 100000.0,
        entry_z_threshold: float = 1.5,
        exit_z_threshold: float = 0.5,
        stop_loss_z_threshold: float = 4.0,
        max_holding_half_lives: float = 3.0,
        adf_pvalue_threshold: float = 0.10,
    ):
        self.data_handler = data_handler
        self.events_queue = events_queue
        self.pairs_config = pairs_config  # List of dicts: [{'ticker_a': 'X', 'ticker_b': 'Y', 'hedge_ratio': 1.2, 'half_life': 25}]
        self.risk_manager = risk_manager
        if (
            initial_capital <= 0
            or risk_manager.max_active_pairs <= 0
            or entry_z_threshold <= 0
            or exit_z_threshold < 0
            or exit_z_threshold >= entry_z_threshold
            or stop_loss_z_threshold <= entry_z_threshold
            or max_holding_half_lives <= 0
            or not 0 < adf_pvalue_threshold < 1
        ):
            raise ValueError("Capital, risk limits, and strategy thresholds must satisfy their configured bounds.")
        self.initial_capital = initial_capital
        self.entry_z_threshold = entry_z_threshold
        self.exit_z_threshold = exit_z_threshold
        self.stop_loss_z_threshold = stop_loss_z_threshold
        self.max_holding_half_lives = max_holding_half_lives
        self.adf_pvalue_threshold = adf_pvalue_threshold
        
        # State tracking per pair: {pair_id: {'state': 'FLAT', 'bars_held': 0, 'entry_z': 0.0}}
        self.pair_states = {f"{p['ticker_a']}_{p['ticker_b']}": {
            'state': 'FLAT',
            'bars_held': 0,
            'entry_z': 0.0,
            'trade_id': None,
            'trade': None,
        } for p in self.pairs_config}
        self.trade_log = []

    def _pair_quantities(self, price_a: float, price_b: float, hedge_ratio: float) -> tuple[int, int]:
        gross_per_pair = (
            self.initial_capital
            * self.risk_manager.max_leverage
            / self.risk_manager.max_active_pairs
        )
        gross_per_unit = price_a + abs(hedge_ratio) * price_b
        if gross_per_unit <= 0:
            return 0, 0

        quantity_a = int(gross_per_pair / gross_per_unit)
        quantity_b = int(quantity_a * abs(hedge_ratio))
        return quantity_a, quantity_b

    def compute_signals(self, event) -> None:
        bars_df = self.data_handler.get_latest_bars(100)
        if len(bars_df) < 60:
            return

        current_time = self.data_handler.get_latest_bar_datetime()
        for pair in self.pairs_config:
            t_a = pair['ticker_a']
            t_b = pair['ticker_b']
            hr = pair['hedge_ratio']
            intercept = pair.get('intercept', 0.0)
            hl = pair.get('half_life', 30)
            pair_key = f"{t_a}_{t_b}"
            state_info = self.pair_states[pair_key]

            if t_a not in bars_df.columns or t_b not in bars_df.columns:
                continue

            p_a = bars_df[t_a]
            p_b = bars_df[t_b]
            spread = p_a - (intercept + hr * p_b)
            
            # Rolling statistics for Z-score
            window = min(len(spread), max(20, int(2 * hl)))
            rolling_mean = spread.rolling(window=window).mean()
            rolling_std = spread.rolling(window=window).std()

            current_spread = spread.iloc[-1]
            mean_s = rolling_mean.iloc[-1]
            std_s = rolling_std.iloc[-1]

            if std_s == 0 or pd.isna(std_s):
                continue

            z_score = (current_spread - mean_s) / std_s

            # 1. Structural Break Check (Rolling ADF on spread)
            adf_pvalue = 1.0
            try:
                adf_res = adfuller(spread.dropna(), autolag='AIC', result_object=False)
                adf_pvalue = adf_res[1]
            except Exception:
                pass

            current_state = state_info['state']
            active_pairs_count = sum(
                1 for state in self.pair_states.values() if state['state'] != 'FLAT'
            )

            # --- EXIT RULES ---
            if current_state != 'FLAT':
                state_info['bars_held'] += 1
                
                exit_reason = None
                if abs(z_score) <= self.exit_z_threshold:
                    exit_reason = "Mean Reversion"
                elif abs(z_score) > self.stop_loss_z_threshold:
                    exit_reason = "Stop Loss"
                elif state_info['bars_held'] >= (self.max_holding_half_lives * hl):
                    exit_reason = "Time Stop"
                elif adf_pvalue > self.adf_pvalue_threshold:
                    exit_reason = "ADF Break"

                if exit_reason is not None:
                    metadata = {
                        'trade_id': state_info['trade_id'],
                        'pair_id': pair_key,
                        'action': 'EXIT',
                        'direction': current_state,
                        'z_score': float(z_score),
                        'exit_reason': exit_reason,
                    }
                    self.events_queue.put(SignalEvent(
                        current_time, t_a, 'EXIT', strength=1.0, metadata=metadata
                    ))
                    self.events_queue.put(SignalEvent(
                        current_time, t_b, 'EXIT', strength=1.0, metadata=metadata
                    ))
                    trade = state_info['trade']
                    if trade is not None:
                        trade.update({
                            'exit_date': current_time.strftime('%Y-%m-%d'),
                            'exit_z': float(z_score),
                            'holding_days': max((current_time - trade['entry_datetime']).days, 0),
                            'holding_bars': state_info['bars_held'],
                            'exit_reason': exit_reason,
                        })
                    state_info['state'] = 'FLAT'
                    state_info['bars_held'] = 0
                    state_info['trade_id'] = None
                    state_info['trade'] = None
                    print(f"[{current_time.strftime('%Y-%m-%d')}] EXIT Pair {pair_key} | Reason: {exit_reason}, Z={z_score:.2f}, ADF p={adf_pvalue:.3f}")

            # --- ENTRY RULES ---
            elif current_state == 'FLAT':
                if adf_pvalue <= self.adf_pvalue_threshold: # Only enter if cointegrated
                    if z_score > self.entry_z_threshold:
                        # Short spread: Sell A, Buy B
                        quantity_a, quantity_b = self._pair_quantities(
                            float(p_a.iloc[-1]), float(p_b.iloc[-1]), hr
                        )
                        if quantity_a > 0 and quantity_b > 0 and self.risk_manager.validate_order(
                            self.initial_capital,
                            self.initial_capital * self.risk_manager.max_leverage / self.risk_manager.max_active_pairs,
                            active_pairs_count,
                        ):
                            trade_id = f"{pair_key}:{current_time.isoformat()}"
                            metadata = {
                                'trade_id': trade_id,
                                'pair_id': pair_key,
                                'action': 'ENTRY',
                                'direction': 'SHORT_SPREAD',
                                'z_score': float(z_score),
                            }
                            self.events_queue.put(SignalEvent(
                                current_time, t_a, 'SHORT', strength=abs(z_score),
                                quantity=quantity_a, metadata=metadata
                            ))
                            self.events_queue.put(SignalEvent(
                                current_time, t_b, 'LONG', strength=abs(z_score),
                                quantity=quantity_b, metadata=metadata
                            ))
                            state_info['state'] = 'SHORT_SPREAD'
                            state_info['bars_held'] = 0
                            state_info['entry_z'] = z_score
                            state_info['trade_id'] = trade_id
                            trade = {
                                **metadata,
                                'ticker_a': t_a,
                                'ticker_b': t_b,
                                'entry_date': current_time.strftime('%Y-%m-%d'),
                                'entry_datetime': current_time,
                                'entry_z': float(z_score),
                                'hedge_ratio': float(hr),
                                'half_life': float(hl),
                            }
                            state_info['trade'] = trade
                            self.trade_log.append(trade)
                            print(f"[{current_time.strftime('%Y-%m-%d')}] ENTER SHORT SPREAD {pair_key} | Z={z_score:.2f}")

                    elif z_score < -self.entry_z_threshold:
                        # Long spread: Buy A, Sell B
                        quantity_a, quantity_b = self._pair_quantities(
                            float(p_a.iloc[-1]), float(p_b.iloc[-1]), hr
                        )
                        if quantity_a > 0 and quantity_b > 0 and self.risk_manager.validate_order(
                            self.initial_capital,
                            self.initial_capital * self.risk_manager.max_leverage / self.risk_manager.max_active_pairs,
                            active_pairs_count,
                        ):
                            trade_id = f"{pair_key}:{current_time.isoformat()}"
                            metadata = {
                                'trade_id': trade_id,
                                'pair_id': pair_key,
                                'action': 'ENTRY',
                                'direction': 'LONG_SPREAD',
                                'z_score': float(z_score),
                            }
                            self.events_queue.put(SignalEvent(
                                current_time, t_a, 'LONG', strength=abs(z_score),
                                quantity=quantity_a, metadata=metadata
                            ))
                            self.events_queue.put(SignalEvent(
                                current_time, t_b, 'SHORT', strength=abs(z_score),
                                quantity=quantity_b, metadata=metadata
                            ))
                            state_info['state'] = 'LONG_SPREAD'
                            state_info['bars_held'] = 0
                            state_info['entry_z'] = z_score
                            state_info['trade_id'] = trade_id
                            trade = {
                                **metadata,
                                'ticker_a': t_a,
                                'ticker_b': t_b,
                                'entry_date': current_time.strftime('%Y-%m-%d'),
                                'entry_datetime': current_time,
                                'entry_z': float(z_score),
                                'hedge_ratio': float(hr),
                                'half_life': float(hl),
                            }
                            state_info['trade'] = trade
                            self.trade_log.append(trade)
                            print(f"[{current_time.strftime('%Y-%m-%d')}] ENTER LONG SPREAD {pair_key} | Z={z_score:.2f}")