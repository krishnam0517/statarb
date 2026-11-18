import os
import sys
import pandas as pd

try:
    from src.walk_forward import WalkForwardOptimizer
except ImportError:
    sys.path.append(os.path.abspath(os.path.dirname(__file__)))
    from src.walk_forward import WalkForwardOptimizer

def evaluate():
    print("Executing Walk-Forward Optimization & Performance Degradation Analysis...")
    optimizer = WalkForwardOptimizer(train_window_days=504, test_window_days=126)
    oos_equity, is_sharpe, oos_sharpe = optimizer.run_walk_forward()
    
    degradation_pct = ((is_sharpe - oos_sharpe) / is_sharpe) * 100 if is_sharpe > 0 else 0.0

    comparison_data = {
        "Evaluation Phase": ["In-Sample (Overfit / Train)", "Out-of-Sample (Walk-Forward Test)"],
        "Annualized Sharpe Ratio": [f"{is_sharpe:.2f}", f"{oos_sharpe:.2f}"],
        "Performance Drop": ["-", f"{degradation_pct:.1f}% degradation"]
    }
    
    df_results = pd.DataFrame(comparison_data)
    
    print("\n==========================================================")
    print("      IN-SAMPLE VS. OUT-OF-SAMPLE PERFORMANCE DROP        ")
    print("==========================================================")
    print(df_results.to_string(index=False))
    print("==========================================================")
    print(f"Stitched OOS Equity Curve Data Points: {len(oos_equity)}")

if __name__ == "__main__":
    evaluate()