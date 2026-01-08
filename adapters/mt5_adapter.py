"""
MT5 Adapter - Bridge between H3Tech V7 and MetaTrader 5 Terminal.
"""

import MetaTrader5 as mt5
import pandas as pd
from datetime import datetime
import logging
import time
from typing import Optional, Dict, Any, Union
from enum import Enum

class OrderStatus(Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    ERROR = "ERROR"

class OrderResult:
    def __init__(self, status: OrderStatus, ticket: int = 0, 
                 price: float = 0.0, volume: float = 0.0, message: str = ""):
        self.status = status
        self.ticket = ticket
        self.price_executed = price
        self.volume_executed = volume
        self.message = message

class MT5Adapter:
    """
    Handles all communication with the MetaTrader 5 terminal.
    """
    
    def __init__(self, server: str = "", login: int = 0, password: str = ""):
        self.server = server
        self.login = login
        self.password = password
        self.connected = False
        self._logger = logging.getLogger("H3Tech.Adapter")

    def connect(self) -> bool:
        """Establishes connection to MT5 terminal."""
        try:
            # Tenta inicializar
            if not mt5.initialize():
                self._logger.error(f"MT5 initialize failed, error code = {mt5.last_error()}")
                return False

            # Se tiver login/senha configurado (opcional, senão usa o atual)
            if self.login != 0 and self.password != "":
                authorized = mt5.login(self.login, password=self.password, server=self.server)
                if not authorized:
                    self._logger.error(f"MT5 login failed, error code = {mt5.last_error()}")
                    return False

            self.connected = True
            
            # Info da conta para log
            account_info = mt5.account_info()
            if account_info:
                self._logger.info(f"Connected to MT5: {account_info.login} ({account_info.server})")
                self._logger.info(f"Balance: {account_info.balance} | Equity: {account_info.equity}")
                if not account_info.trade_allowed:
                    self._logger.warning("WARNING: AutoTrading is disabled for this account!")
                if not mt5.terminal_info().trade_allowed:
                    self._logger.warning("WARNING: AutoTrading is disabled in Terminal settings!")
            
            return True
            
        except Exception as e:
            self._logger.error(f"Connection exception: {e}")
            return False

    def disconnect(self):
        mt5.shutdown()
        self.connected = False
        self._logger.info("MT5 shutdown")

    def is_connected(self) -> bool:
        return self.connected

    def get_account_info(self) -> Dict[str, Any]:
        info = mt5.account_info()
        if info:
            return info._asdict()
        return {}

    def get_tick(self, symbol: str) -> Optional[Dict[str, float]]:
        tick = mt5.symbol_info_tick(symbol)
        if tick:
            return {
                'time': tick.time,
                'bid': tick.bid,
                'ask': tick.ask,
                'last': tick.last,
                'volume': tick.volume
            }
        return None

    def get_data(self, symbol: str, timeframe_str: str, n_bars: int = 100) -> Optional[pd.DataFrame]:
        """
        Fetch OHLCV data.
        timeframe_str: 'M1', 'M5', 'H1', 'D1', etc.
        """
        # Map string to MT5 constant
        tf_map = {
            'M1': mt5.TIMEFRAME_M1,
            'M5': mt5.TIMEFRAME_M5,
            'M15': mt5.TIMEFRAME_M15,
            'M30': mt5.TIMEFRAME_M30,
            'H1': mt5.TIMEFRAME_H1,
            'H4': mt5.TIMEFRAME_H4,
            'D1': mt5.TIMEFRAME_D1,
        }
        
        mt5_tf = tf_map.get(timeframe_str, mt5.TIMEFRAME_M5)
        
        rates = mt5.copy_rates_from_pos(symbol, mt5_tf, 0, n_bars)
        
        if rates is None or len(rates) == 0:
            self._logger.warning(f"No data received for {symbol}")
            return None
            
        # Convert to DataFrame
        df = pd.DataFrame(rates)
        df['time'] = pd.to_datetime(df['time'], unit='s')
        
        # Rename columns to standard lowercase
        df.rename(columns={'tick_volume': 'volume'}, inplace=True)
        
        return df[['time', 'open', 'high', 'low', 'close', 'volume']]

    def send_order(self, order_dict: Dict[str, Any]) -> OrderResult:
        """
        Sends a raw order to MT5.
        order_dict expectation: 
        { 'symbol': 'EURUSD', 'direction': 'BUY'/'SELL', 'size': 0.01, 'sl': 1.10, 'tp': 1.20, 'magic': 123 }
        """
        symbol = order_dict['symbol']
        direction = order_dict['direction']
        volume = order_dict['size']
        
        # Check symbol
        symbol_info = mt5.symbol_info(symbol)
        if not symbol_info:
            return OrderResult(OrderStatus.ERROR, message="Symbol not found")
            
        if not symbol_info.visible:
            if not mt5.symbol_select(symbol, True):
                return OrderResult(OrderStatus.ERROR, message="Cannot select symbol")

        # Prepare request
        action_type = mt5.ORDER_TYPE_BUY if direction == "BUY" else mt5.ORDER_TYPE_SELL
        price = mt5.symbol_info_tick(symbol).ask if direction == "BUY" else mt5.symbol_info_tick(symbol).bid
        
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": float(volume),
            "type": action_type,
            "price": price,
            "sl": float(order_dict.get('sl', 0.0)),
            "tp": float(order_dict.get('tp', 0.0)),
            "deviation": 20,
            "magic": int(order_dict.get('magic', 0)),
            "comment": str(order_dict.get('comment', 'H3Tech V7')),
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }

        # Send
        result = mt5.order_send(request)
        
        if result is None:
             return OrderResult(OrderStatus.ERROR, message="Order send returned None")
             
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            return OrderResult(OrderStatus.FAILED, message=f"MT5 Error: {result.comment} ({result.retcode})")
            
        return OrderResult(
            OrderStatus.SUCCESS, 
            ticket=result.order,
            price=result.price,
            volume=result.volume,
            message="Executed"
        )
    
    def close_position(self, ticket: int) -> OrderResult:
        """Close a specific position by ticket."""
        positions = mt5.positions_get(ticket=ticket)
        if not positions:
            return OrderResult(OrderStatus.ERROR, message="Position not found")
            
        pos = positions[0]
        symbol = pos.symbol
        
        # Close implies opening an opposite order
        action_type = mt5.ORDER_TYPE_SELL if pos.type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_BUY
        price = mt5.symbol_info_tick(symbol).bid if action_type == mt5.ORDER_TYPE_SELL else mt5.symbol_info_tick(symbol).ask
        
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": pos.volume,
            "type": action_type,
            "position": ticket,
            "price": price,
            "deviation": 20,
            "magic": pos.magic,
            "comment": "H3Tech Close",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        
        result = mt5.order_send(request)
        
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            return OrderResult(OrderStatus.FAILED, message=f"Close Failed: {result.comment}")
            
        return OrderResult(OrderStatus.SUCCESS, ticket=result.order, message="Closed")