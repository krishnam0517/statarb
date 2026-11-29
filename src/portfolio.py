import queue
import math
import pandas as pd
import numpy as np
from datetime import datetime

try:
    from src.events import OrderEvent, FillEvent
    from src.costs import CostModel
except ImportError:
    from events import OrderEvent, FillEvent
    from costs import CostModel


class Portfolio:
    def __init__(self, data_handler, events_queue: queue.Queue, initial_capital: float = 100000.0):
        self.data_handler = data_handler
        self.events_queue = events_queue
        self.initial_capital = initial_capital
        
        self.bars = 0
        self.datetime = self.data_handler.get_latest_bar_datetime()
        
        self.current_positions = {ticker: 0 for ticker in self.data_handler.symbol_data.columns}
        self.current_holdings = {ticker: 0.0 for ticker in self.data_handler.symbol_data.columns}
        
        self.cash = initial_capital
        self.total_equity = initial_capital
        
        self.all_holdings = []
        self.fill_log = []
        self.borrow_log = []
        self.commissions_paid = 0.0
        self.borrow_costs_paid = 0.0
        self.cost_model = CostModel()
        self.last_borrow_date = None
        self.position_trade_ids = {ticker: None for ticker in self.data_handler.symbol_data.columns}

    def update_timeindex(self, event) -> None:
        self.bars += 1
        self.datetime = self.data_handler.get_latest_bar_datetime()
        elapsed_days = (
            max((self.datetime - self.last_borrow_date).days, 0)
            if self.last_borrow_date is not None
            else 0
        )
        
        market_value_holdings = 0.0
        for ticker in self.current_positions.keys():
            try:
                price = self.data_handler.get_latest_bar(ticker)
                val = self.current_positions[ticker] * price
                self.current_holdings[ticker] = val
                market_value_holdings += val
                if self.current_positions[ticker] < 0 and elapsed_days:
                    borrow_fee = self.cost_model.calculate_borrow_fee(
                        abs(self.current_positions[ticker]) * price,
                        elapsed_days,
                    )
                    self.cash -= borrow_fee
                    self.borrow_costs_paid += borrow_fee
                    self.borrow_log.append({
                        'datetime': self.datetime,
                        'ticker': ticker,
                        'trade_id': self.position_trade_ids[ticker],
                        'amount': borrow_fee,
                    })
            except KeyError:
                pass
        
        self.last_borrow_date = self.datetime
        self.total_equity = self.cash + market_value_holdings
        
        self.all_holdings.append({
            'datetime': self.datetime,
            'cash': self.cash,
            'market_value': market_value_holdings,
            'equity': self.total_equity,
            'commissions_paid': self.commissions_paid,
            'borrow_costs_paid': self.borrow_costs_paid,
        })

    def update_signal(self, event) -> None:
        if event.type != 'SIGNAL':
            return

        ticker = event.ticker
        if ticker not in self.current_positions:
            raise KeyError(f"Signal ticker '{ticker}' is not in the portfolio universe.")

        direction = event.signal_type
        current_position = self.current_positions[ticker]
        price = self.data_handler.get_latest_bar(ticker)
        if not math.isfinite(price) or price <= 0:
            raise ValueError(f"Cannot size an order for '{ticker}' at price {price}.")

        if direction == 'EXIT':
            if current_position == 0:
                return
            order_direction = 'SELL' if current_position > 0 else 'BUY'
            quantity = abs(current_position)
        elif direction in ('LONG', 'SHORT'):
            if current_position != 0:
                return
            quantity = event.quantity
            if quantity is None:
                quantity = int((self.cash * 0.995) / price)
            elif quantity <= 0:
                raise ValueError("Signal quantity must be positive.")
            if quantity == 0:
                return
            order_direction = 'BUY' if direction == 'LONG' else 'SELL'
        else:
            raise ValueError(f"Unsupported portfolio signal '{direction}'.")

        order = OrderEvent(
            self.datetime,
            ticker,
            'MKT',
            quantity,
            order_direction,
            metadata=event.metadata,
        )
        self.events_queue.put(order)

    def update_fill(self, event: FillEvent) -> None:
        fill_dir = 1 if event.direction == 'BUY' else -1
        cost = event.fill_cost
        quantity = event.quantity
        commission = event.commission
        
        cash_change = fill_dir * quantity * cost + commission
        self.cash -= cash_change
        self.current_positions[event.ticker] += fill_dir * quantity
        self.commissions_paid += commission
        metadata = dict(event.metadata)
        self.fill_log.append({
            'datetime': event.timestamp,
            'ticker': event.ticker,
            'quantity': quantity,
            'direction': event.direction,
            'price': cost,
            'commission': commission,
            'metadata': metadata,
        })
        if metadata.get('action') == 'ENTRY':
            self.position_trade_ids[event.ticker] = metadata.get('trade_id')
        elif metadata.get('action') == 'EXIT':
            self.position_trade_ids[event.ticker] = None