import numpy as np
from scipy.stats import norm

class DeflatedSharpeRatio:
    """
    Calculates the Deflated Sharpe Ratio (Bailey & López de Prado) 
    to adjust for backtest overfitting and multiple testing bias.
    """
    @staticmethod
    def calculate_dsr(
        observed_sr: float, 
        num_trials: int, 
        num_returns: int, 
        skew: float = 0.0, 
        kurtosis: float = 3.0, 
        benchmark_sr: float = 0.0
    ) -> float:
        """
        Returns the probability (p-value) that the true Sharpe ratio is greater than zero
        after adjusting for multiple trials and non-normality.
        """
        # Euler-Mascheroni constant
        gamma = 0.5772156649
        
        # Expected maximum Sharpe ratio under the null hypothesis across N trials
        expected_max_sr = benchmark_sr + np.sqrt(1.0 - gamma) * np.sqrt(2.0 * np.log(max(num_trials, 1)))
        
        # Variance adjustment for non-normality
        sr_variance = (1.0 - skew * observed_sr + ((kurtosis - 1.0) / 4.0) * (observed_sr**2)) / max(num_returns - 1, 1)
        
        if sr_variance <= 0:
            return 0.0
            
        dsr_z = (observed_sr - expected_max_sr) / np.sqrt(sr_variance)
        return float(norm.cdf(dsr_z))

if __name__ == "__main__":
    dsr_val = DeflatedSharpeRatio.calculate_dsr(observed_sr=1.8, num_trials=50, num_returns=1000, skew=-0.5, kurtosis=4.2)
    print(f"Sample Deflated Sharpe Probability: {dsr_val:.4f}")