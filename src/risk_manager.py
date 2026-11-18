import pandas as pd
import numpy as np

class RiskManager:
    """
    Enforces portfolio-level risk limits including max leverage, 
    max concurrent pairs, and drawdown circuit breakers.
    """
    def __init__(
        self,
        max_leverage: float = 1.5,
        max_active_pairs: int = 5,
        max_drawdown_pct: float = 0.08  # 8% circuit breaker
    ):
        self.max_leverage = max_leverage
        self.max_active_pairs = max_active_pairs
        self.max_drawdown_pct = max_drawdown_pct
        self.peak_equity = 100000.0
        self.circuit_breaker_triggered = False

    def check_circuit_breaker(self, current_equity: float) -> bool:
        """Updates peak equity and checks if drawdown exceeds threshold."""
        if current_equity > self.peak_equity:
            self.peak_equity = current_equity
        
        drawdown = (self.peak_equity - current_equity) / self.peak_equity
        if drawdown >= self.max_drawdown_pct:
            self.circuit_breaker_triggered = True
            print(f"CIRCUIT BREAKER TRIGGERED: Drawdown of {drawdown*100:.2f}% exceeds limit of {self.max_drawdown_pct*100}%!")
        
        return self.circuit_breaker_triggered

    def validate_order(self, current_equity: float, gross_exposure: float, active_pairs_count: int) -> bool:
        """Returns True if the new order complies with portfolio risk limits."""
        if self.circuit_breaker_triggered:
            return False
        
        leverage = gross_exposure / current_equity if current_equity > 0 else 0.0
        if leverage > self.max_leverage:
            return False
            
        if active_pairs_count >= self.max_active_pairs:
            return False
            
        return True