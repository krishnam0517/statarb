import os
import sys
import pandas as pd

try:
    from src.backtester import Backtester
    from src.risk_manager import RiskManager
    from src.multi_pair_strategy import MultiPairStatArbStrategy
except ImportError:
    sys.path.append(os.path.abspath(os.path.dirname(__file__)))
    from src.backtester import Backtester
    from src.risk_manager import RiskManager
    from src.multi_pair_strategy import MultiPairStatArbStrategy

def run_portfolio():
    print("Initializing Multi-Pair Portfolio Backtest...")
    bt = Backtester(initial_capital=100000.0)
    
    columns = list(bt.data_handler.symbol_data.columns)
    pairs_config = [
        {'ticker_a': columns[0], 'ticker_b': columns[1], 'hedge_ratio': 1.15, 'half_life': 25},
        {'ticker_a': columns[2], 'ticker_b': columns[3], 'hedge_ratio': 0.95, 'half_life': 35},
        {'ticker_a': columns[4], 'ticker_b': columns[5], 'hedge_ratio': 1.05, 'half_life': 20}
    ]
    
    risk_manager = RiskManager(
        max_leverage=1.5,
        max_active_pairs=3,
        max_drawdown_pct=0.10
    )
    
    strategy = MultiPairStatArbStrategy(
        bt.data_handler,
        bt.events_queue,
        pairs_config,
        risk_manager,
        initial_capital=bt.portfolio.initial_capital,
    )
    
    bt.set_strategy(strategy)
    equity_df = bt.run_backtest()
    
    print("\n==========================================")
    print("      MULTI-PAIR PORTFOLIO RESULTS        ")
    print("==========================================")
    print(f"Initial Capital: $100,000.00")
    print(f"Final Equity:    ${equity_df['equity'].iloc[-1]:,.2f}")
    total_return = ((equity_df['equity'].iloc[-1] - 100000.0) / 100000.0) * 100
    print(f"Total Return:    {total_return:.2f}%")
    print("==========================================")

if __name__ == "__main__":
    run_portfolio()