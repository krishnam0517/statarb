import numpy as np
import pandas as pd
from itertools import combinations

class ProbabilityOfBacktestOverfitting:
    """
    Computes the Probability of Backtest Overfitting (PBO) via CSCV 
    (Bailey, Borwein, López de Prado, Zhu, 2017).
    """
    @staticmethod
    def compute_pbo(perf_matrix: np.ndarray, n_splits: int = 16) -> float:
        """
        perf_matrix: shape (n_strategies, n_time_periods)
        """
        n_strategies, n_periods = perf_matrix.shape
        s_indices = np.array_split(np.arange(n_periods), n_splits)
        
        half_splits = n_splits // 2
        train_combinations = list(combinations(range(n_splits), half_splits))
        
        overfit_count = 0
        total_valid = 0

        for train_idx in train_combinations:
            test_idx = tuple(i for i in range(n_splits) if i not in train_idx)
            
            is_data = np.hstack([perf_matrix[:, s_indices[i]] for i in train_idx])
            oos_data = np.hstack([perf_matrix[:, s_indices[i]] for i in test_idx])
            
            is_sharpes = np.mean(is_data, axis=1) / (np.std(is_data, axis=1) + 1e-8)
            best_is_idx = np.argmax(is_sharpes)
            
            oos_sharpes = np.mean(oos_data, axis=1) / (np.std(oos_data, axis=1) + 1e-8)
            
            ranked_oos = np.argsort(np.argsort(oos_sharpes)) / float(n_strategies)
            optimal_oos_rank = ranked_oos[best_is_idx]
            
            if optimal_oos_rank < 0.5:
                overfit_count += 1
            total_valid += 1

        return float(overfit_count / max(total_valid, 1))

if __name__ == "__main__":
    np.random.seed(42)
    mock_matrix = np.random.normal(0.001, 0.02, size=(30, 200))
    pbo = ProbabilityOfBacktestOverfitting.compute_pbo(mock_matrix)
    print(f"Sample PBO Result: {pbo:.4f}")