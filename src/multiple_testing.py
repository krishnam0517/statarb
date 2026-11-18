import numpy as np
import pandas as pd

class MultipleTestingCorrector:
    """
    Applies Benjamini-Hochberg Procedure to control False Discovery Rate (FDR).
    """
    @staticmethod
    def benjamini_hochberg(p_values: list, q: float = 0.05) -> list:
        """
        Takes a list of p-values and returns boolean mask of accepted hypotheses.
        """
        n = len(p_values)
        if n == 0:
            return []
            
        sorted_indices = np.argsort(p_values)
        sorted_p = np.array(p_values)[sorted_indices]
        
        # BH critical values: (i / n) * q
        critical_values = (np.arange(1, n + 1) / n) * q
        
        # Find largest p-value satisfying p_i <= (i/n)*q
        sub_passing = sorted_p <= critical_values
        if not np.any(sub_passing):
            return [False] * n
            
        max_passing_idx = np.max(np.where(sub_passing)[0])
        
        accepted = [False] * n
        for idx in range(max_passing_idx + 1):
            accepted[sorted_indices[idx]] = True
            
        return accepted