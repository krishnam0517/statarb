import pandas as pd
import numpy as np

class PerformanceMetrics:
    """
    Computes institutional-grade quantitative trading metrics:
    CAGR, Annualized Sharpe, Sortino, Max Drawdown, and Turnover.
    """
    @staticmethod
    def calculate_cagr(equity_series: pd.Series, periods_per_year: int = 252) -> float:
        if len(equity_series) < 2:
            return 0.0
        total_return = equity_series.iloc[-1] / equity_series.iloc[0]
        years = len(equity_series) / periods_per_year
        if years <= 0:
            return 0.0
        return float((total_return ** (1.0 / years)) - 1.0)

    @staticmethod
    def calculate_sharpe(returns: pd.Series, risk_free_rate: float = 0.0, periods_per_year: int = 252) -> float:
        excess_returns = returns - (risk_free_rate / periods_per_year)
        std = excess_returns.std()
        if std == 0 or np.isnan(std):
            return 0.0
        return float((excess_returns.mean() / std) * np.sqrt(periods_per_year))

    @staticmethod
    def calculate_sortino(returns: pd.Series, risk_free_rate: float = 0.0, periods_per_year: int = 252) -> float:
        excess_returns = returns - (risk_free_rate / periods_per_year)
        downside_returns = excess_returns[excess_returns < 0]
        downside_std = downside_returns.std()
        if downside_std == 0 or np.isnan(downside_std):
            return 0.0
        return float((excess_returns.mean() / downside_std) * np.sqrt(periods_per_year))

    @staticmethod
    def calculate_max_drawdown(equity_series: pd.Series) -> float:
        rolling_max = equity_series.cummax()
        drawdown = (equity_series - rolling_max) / rolling_max
        return float(drawdown.min())

    @staticmethod
    def calculate_turnover(trades_df: pd.DataFrame, initial_capital: float) -> float:
        if trades_df.empty or 'value' not in trades_df.columns:
            return 0.0
        total_traded_value = trades_df['value'].abs().sum()
        return float(total_traded_value / initial_capital)

if __name__ == "__main__":
    print("PerformanceMetrics module loaded successfully.")