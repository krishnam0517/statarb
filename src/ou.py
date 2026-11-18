import numpy as np
import pandas as pd

class OrnsteinUhlenbeck:
    """
    Fits an Ornstein-Uhlenbeck mean-reverting process to price spreads 
    and computes mean-reversion parameters and half-life.
    """
    @staticmethod
    def fit(series: pd.Series) -> dict:
        x = series.dropna()
        x_lag = x.shift(1).dropna()
        x_curr = x.loc[x_lag.index]
        
        # OLS regression: x_curr = a + b * x_lag
        cov = np.cov(x_curr, x_lag)[0, 1]
        var_lag = np.var(x_lag)
        if var_lag == 0 or np.isnan(var_lag):
            return {'theta': 0.0, 'mu': 0.0, 'half_life': np.inf, 'b': 1.0}
        
        b = cov / var_lag
        a = np.mean(x_curr) - b * np.mean(x_lag)
        
        # Parameters: b = exp(-theta * dt), dt = 1
        theta = -np.log(max(b, 1e-8))
        mu = a / (1 - b) if b != 1 else np.mean(x)
        half_life = np.log(2) / theta if theta > 0 else np.inf
        
        return {
            'theta': float(theta),
            'mu': float(mu),
            'half_life': float(half_life),
            'b': float(b)
        }

def test_recover_ou_parameters():
    """Unit test: recover known OU parameters from simulated data."""
    np.random.seed(42)
    n = 2000
    theta_true = 0.05
    mu_true = 10.0
    sigma_true = 0.5
    
    x = np.zeros(n)
    x[0] = mu_true
    for i in range(1, n):
        dx = theta_true * (mu_true - x[i-1]) + sigma_true * np.random.normal()
        x[i] = x[i-1] + dx
        
    series = pd.Series(x)
    res = OrnsteinUhlenbeck.fit(series)
    print(f"True Theta: {theta_true} | Estimated Theta: {res['theta']:.4f}")
    print(f"True Mu: {mu_true} | Estimated Mu: {res['mu']:.4f}")
    print(f"Estimated Half-Life: {res['half_life']:.2f} bars")
    assert abs(res['theta'] - theta_true) < 0.02, "Failed to recover theta accurately."
    print("SUCCESS: OU parameters recovered successfully!")

if __name__ == "__main__":
    test_recover_ou_parameters()