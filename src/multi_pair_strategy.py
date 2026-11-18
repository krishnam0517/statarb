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
    def __init__(self, data_handler, events_queue: queue.Queue, pairs_config: list, risk_manager: RiskManager):
        self.data_handler = data_handler
        self.events_queue = events_queue
        self.pairs_config = pairs_config  # List of dicts: [{'ticker_a': 'X', 'ticker_b': 'Y', 'hedge_ratio': 1.2, 'half_life': 25}]
        self.risk_manager = risk_manager
        
        # State tracking per pair: {pair_id: {'state': 'FLAT', 'bars_held': 0, 'entry_z': 0.0}}
        self.pair_states = {f"{p['ticker_a']}_{p['ticker_b']}": {
            'state': 'FLAT', 'bars_held': 0, 'entry_z': 0.0
        } for p in self.pairs_config}

    def compute_signals(self, event) -> None:
        bars_df = self.data_handler.get_latest_bars(100)
        if len(bars_df) < 60:
            return

        current_time = self.data_handler.get_latest_bar_datetime()
        active_pairs_count = sum(1 for st in self.pair_states.values() if st['state'] != 'FLAT')

        for pair in self.pairs_config:
            t_a = pair['ticker_a']
            t_b = pair['ticker_b']
            hr = pair['hedge_ratio']
            hl = pair.get('half_life', 30)
            pair_key = f"{t_a}_{t_b}"
            state_info = self.pair_states[pair_key]

            if t_a not in bars_df.columns or t_b not in bars_df.columns:
                continue

            p_a = bars_df[t_a]
            p_b = bars_df[t_b]
            spread = p_a - hr * p_b
            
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

            # --- EXIT RULES ---
            if current_state != 'FLAT':
                state_info['bars_held'] += 1
                
                # Exit conditions: Mean reversion (|Z| < 0.5), Stop Loss (|Z| > 4.0), Time Stop (> 3x half-life), Cointegration Break (p > 0.10)
                should_exit = (
                    abs(z_score) <= 0.5 or 
                    abs(z_score) > 4.0 or 
                    state_info['bars_held'] >= (3 * hl) or 
                    adf_pvalue > 0.10
                )

                if should_exit:
                    self.events_queue.put(SignalEvent(current_time, t_a, 'EXIT', strength=1.0))
                    self.events_queue.put(SignalEvent(current_time, t_b, 'EXIT', strength=1.0))
                    state_info['state'] = 'FLAT'
                    state_info['bars_held'] = 0
                    print(f"[{current_time.strftime('%Y-%m-%d')}] EXIT Pair {pair_key} | Reason: Z={z_score:.2f}, ADF p={adf_pvalue:.3f}, Held={state_info['bars_held']}")

            # --- ENTRY RULES ---
            elif current_state == 'FLAT':
                if adf_pvalue <= 0.10: # Only enter if cointegrated
                    if z_score > 2.0:
                        # Short spread: Sell A, Buy B
                        if self.risk_manager.validate_order(100000.0, 50000.0, active_pairs_count):
                            self.events_queue.put(SignalEvent(current_time, t_a, 'SHORT', strength=abs(z_score)))
                            self.events_queue.put(SignalEvent(current_time, t_b, 'LONG', strength=abs(z_score)))
                            state_info['state'] = 'SHORT_SPREAD'
                            state_info['bars_held'] = 0
                            state_info['entry_z'] = z_score
                            print(f"[{current_time.strftime('%Y-%m-%d')}] ENTER SHORT SPREAD {pair_key} | Z={z_score:.2f}")

                    elif z_score < -2.0:
                        # Long spread: Buy A, Sell B
                        if self.risk_manager.validate_order(100000.0, 50000.0, active_pairs_count):
                            self.events_queue.put(SignalEvent(current_time, t_a, 'LONG', strength=abs(z_score)))
                            self.events_queue.put(SignalEvent(current_time, t_b, 'SHORT', strength=abs(z_score)))
                            state_info['state'] = 'LONG_SPREAD'
                            state_info['bars_held'] = 0
                            state_info['entry_z'] = z_score
                            print(f"[{current_time.strftime('%Y-%m-%d')}] ENTER LONG SPREAD {pair_key} | Z={z_score:.2f}")