import numpy as np
import pandas as pd

class KalmanHedgeRatio:
    """
    Dynamic linear Kalman Filter for estimating time-varying hedge ratio (beta) and intercept (alpha).
    State vector theta = [alpha, beta]^T
    Measurement: y_t = alpha + beta * x_t + v_t
    """
    def __init__(self, delta: float = 1e-4, r: float = 1e-3):
        self.delta = delta  # Process noise covariance scaling
        self.r = r          # Measurement noise variance

    def estimate(self, y: pd.Series, x: pd.Series) -> pd.DataFrame:
        n = len(y)
        beta = np.zeros(n)
        alpha = np.zeros(n)
        spread = np.zeros(n)

        theta = np.zeros(2) # [alpha, beta]
        P = np.eye(2) * 1.0 # Error covariance
        
        F = np.eye(2)       # State transition matrix
        Q = self.delta * np.eye(2) # Process noise covariance

        for t in range(n):
            xt = x.iloc[t]
            yt = y.iloc[t]

            if t == 0:
                theta = np.array([yt, 1.0])
                P = np.eye(2) * 1.0
            else:
                # Predict step
                theta_pred = F @ theta
                P_pred = F @ P @ F.T + Q

                # Measurement vector H_t = [1, xt]
                H = np.array([1.0, xt])

                # Update step
                y_pred = H @ theta_pred
                error = yt - y_pred
                S = H @ P_pred @ H.T + self.r
                K = P_pred @ H / S

                theta = theta_pred + K * error
                P = (np.eye(2) - np.outer(K, H)) @ P_pred

            alpha[t] = theta[0]
            beta[t] = theta[1]
            spread[t] = yt - (alpha[t] + beta[t] * xt)

        return pd.DataFrame({
            'alpha': alpha,
            'beta': beta,
            'spread': spread
        }, index=y.index)

def test_kalman_vs_rolling_ols():
    """Unit test: Kalman tracks a changing hedge ratio better than rolling OLS."""
    np.random.seed(42)
    n = 500
    x = np.linspace(10, 50, n) + np.random.normal(0, 1, n)
    true_beta = np.linspace(1.5, 2.5, n)
    y = 2.0 + true_beta * x + np.random.normal(0, 0.5, n)
    
    y_s = pd.Series(y)
    x_s = pd.Series(x)

    kf = KalmanHedgeRatio(delta=1e-3, r=1e-2)
    res = kf.estimate(y_s, x_s)
    kalman_beta = res['beta']

    rolling_beta = []
    for i in range(n):
        if i < 30:
            rolling_beta.append(1.5)
        else:
            sub_y = y_s.iloc[i-30:i]
            sub_x = x_s.iloc[i-30:i]
            cov = np.cov(sub_y, sub_x)[0,1]
            var_x = np.var(sub_x)
            rolling_beta.append(cov / var_x if var_x > 0 else 1.5)
    rolling_beta = pd.Series(rolling_beta)

    mse_kalman = np.mean((kalman_beta.iloc[30:] - true_beta[30:])**2)
    mse_rolling = np.mean((rolling_beta.iloc[30:] - true_beta[30:])**2)

    print(f"Kalman MSE: {mse_kalman:.5f} | Rolling OLS MSE: {mse_rolling:.5f}")
    assert mse_kalman < mse_rolling, "Kalman filter should track changing beta better than rolling OLS."
    print("SUCCESS: Kalman filter tracked dynamic hedge ratio better than rolling OLS!")

if __name__ == "__main__":
    test_kalman_vs_rolling_ols()