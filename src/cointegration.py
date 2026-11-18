import pandas as pd
import numpy as np
from statsmodels.tsa.stattools import adfuller, coint
from statsmodels.tsa.vector_ar.vecm import coint_johansen

class CointegrationTester:
    """
    Tests stationarity, Engle-Granger cointegration, Johansen cointegration,
    and computes mean-reversion half-life and Hurst exponents.
    """
    @staticmethod
    def adf_test(series: pd.Series) -> float:
        """Returns p-value of ADF test."""
        result = adfuller(series.dropna(), autolag='AIC')
        return result[1]

    @staticmethod
    def engle_granger(price_a: pd.Series, price_b: pd.Series) -> tuple:
        """
        Runs Engle-Granger two-step cointegration test.
        Returns (hedge_ratio, p_value).
        """
        score, p_value, _ = coint(price_a, price_b)
        # Estimate hedge ratio via OLS
        reg_res = np.polyfit(price_b, price_a, 1)
        hedge_ratio = reg_res[0]
        return hedge_ratio, p_value

    @staticmethod
    def calculate_half_life(spread: pd.Series) -> float:
        """
        Calculates Ornstein-Uhlenbeck mean-reversion half-life.
        """
        spread_lag = spread.shift(1).dropna()
        spread_ret = spread.diff().dropna()
        
        # Align indices
        df = pd.concat([spread_ret, spread_lag], axis=1).dropna()
        df.columns = ['dx', 'x_lag']
        
        # OLS regression: dx = lambda * x_lag + c
        cov = np.cov(df['dx'], df['x_lag'])[0, 1]
        var = np.var(df['x_lag'])
        
        if var == 0:
            return np.inf
            
        lam = cov / var
        half_life = -np.log(2) / lam if lam < 0 else np.inf
        return float(half_life)

    @staticmethod
    def calculate_hurst(spread: pd.Series, lags: range = range(2, 20)) -> float:
        """
        Calculates the Hurst exponent to check for mean-reversion (H < 0.5).
        """
        ts = spread.dropna().values
        tau = [np.sqrt(np.std(ts[lag:] - ts[:-lag])) for lag in lags]
        
        if any(t == 0 for t in tau):
            return 0.5
            
        poly = np.polyfit(np.log(lags), np.log(tau), 1)
        return float(poly[0] * 2.0)