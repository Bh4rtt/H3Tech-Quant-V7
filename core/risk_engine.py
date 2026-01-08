"""
Risk Engine - The Ultimate Authority for Trading Risk Management.

This module implements a sophisticated, production-grade risk management system
that enforces trading limits, calculates position sizes using quantitative methods,
and protects the portfolio from ruin through multiple layers of protection.
"""

import threading
import time
from typing import Dict, Optional, Tuple, Any, List
from decimal import Decimal, ROUND_DOWN
from datetime import datetime, time as dt_time
import numpy as np

# Imports corrigidos (sem h3tech_v7)
from core.event_bus import EventBus
from infrastructure.config_manager import ConfigManager
from core.portfolio_manager import PortfolioManager

class RiskEngine:
    """
    Singleton Risk Engine for quantitative trading risk management.
    """
    
    _instance: Optional['RiskEngine'] = None
    _lock = threading.Lock()
    
    def __new__(cls) -> 'RiskEngine':
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialize()
            return cls._instance
    
    def _initialize(self) -> None:
        """Initialize risk engine internal state."""
        self._daily_pnl: Decimal = Decimal('0.0')
        self._daily_trades: int = 0
        self._strategy_pnl: Dict[str, Decimal] = {}
        self._strategy_trades: Dict[str, int] = {}
        
        self._equity_peak: Decimal = Decimal('0.0')
        self._current_equity: Decimal = Decimal('0.0')
        self._max_drawdown: Decimal = Decimal('0.0')
        self._current_drawdown: Decimal = Decimal('0.0')
        
        # Defaults
        self._max_daily_loss_pct: Decimal = Decimal('0.02')
        self._max_drawdown_pct: Decimal = Decimal('0.05')
        self._risk_per_trade_pct: Decimal = Decimal('0.01')
        self._min_margin_ratio: Decimal = Decimal('2.0')
        self._max_position_size_pct: Decimal = Decimal('0.1')
        
        self._state_lock = threading.RLock()
        self._event_bus = EventBus.instance()
        self._config_manager = ConfigManager.instance()
        self._portfolio_manager = PortfolioManager.instance()
        self._logger = self._get_logger()
        
        self._symbol_config: Dict[str, Dict[str, Any]] = {}
        self._last_reset_date: Optional[datetime.date] = None
        self._initialize_daily_state()
        
        self._logger.info("Risk Engine initialized with default risk limits")
    
    @staticmethod
    def _get_logger() -> Any:
        import logging
        return logging.getLogger(__name__)
    
    @classmethod
    def instance(cls) -> 'RiskEngine':
        if cls._instance is None:
            cls._instance = RiskEngine()
        return cls._instance
    
    def _initialize_daily_state(self) -> None:
        current_date = datetime.now().date()
        
        with self._state_lock:
            if self._last_reset_date != current_date:
                self._daily_pnl = Decimal('0.0')
                self._daily_trades = 0
                self._strategy_pnl.clear()
                self._strategy_trades.clear()
                self._last_reset_date = current_date
                self._logger.info(f"Daily risk metrics reset for {current_date}")
                self._load_risk_limits()
    
    def _load_risk_limits(self) -> None:
        try:
            val = self._config_manager.get_float('risk.max_daily_loss_pct', 0.02)
            self._max_daily_loss_pct = Decimal(str(val))
            
            val = self._config_manager.get_float('risk.max_drawdown_pct', 0.05)
            self._max_drawdown_pct = Decimal(str(val))
            
            val = self._config_manager.get_float('risk.risk_per_trade_pct', 0.01)
            self._risk_per_trade_pct = Decimal(str(val))
            
        except Exception as e:
            self._logger.error(f"Failed to load risk limits: {e}")
    
    def update_equity(self, equity: float) -> None:
        if equity < 0: return
        equity_decimal = Decimal(str(equity))
        
        with self._state_lock:
            self._initialize_daily_state()
            old_equity = self._current_equity
            self._current_equity = equity_decimal
            
            if equity_decimal > self._equity_peak:
                self._equity_peak = equity_decimal
            
            if self._equity_peak > Decimal('0.0'):
                self._current_drawdown = (self._equity_peak - equity_decimal) / self._equity_peak
                if self._current_drawdown > self._max_drawdown:
                    self._max_drawdown = self._current_drawdown
            
            if abs(equity_decimal - old_equity) > old_equity * Decimal('0.01'):
                self.check_circuit_breakers()

    def can_trade(self, strategy_id: str, symbol: Optional[str] = None) -> bool:
        with self._state_lock:
            self._initialize_daily_state()
            
            if self._is_daily_loss_limit_breached():
                return False
            
            if self._current_drawdown >= self._max_drawdown_pct:
                return False
                
            try:
                from core.kill_switch import KillSwitch
                ks = KillSwitch.instance()
                if not ks.can_trade(symbol):
                    return False
            except ImportError:
                pass
            
            return True

    def _is_daily_loss_limit_breached(self) -> bool:
        if self._daily_pnl >= Decimal('0.0'):
            return False
        
        total_capital = self._portfolio_manager.get_total_capital()
        if total_capital > 0:
            daily_loss_pct = abs(self._daily_pnl) / Decimal(str(total_capital))
            return daily_loss_pct >= self._max_daily_loss_pct
        return False

    def calculate_position_size(self, strategy_id: str, symbol: str, entry_price: float, stop_loss_price: float, risk_multiplier: float = 1.0) -> Tuple[float, Dict[str, Any]]:
        with self._state_lock:
            allocated = Decimal(str(self._portfolio_manager.get_allocated_capital(strategy_id)))
            if allocated <= 0: return 0.0, {}
            
            risk_amt = allocated * self._risk_per_trade_pct * Decimal(str(risk_multiplier))
            price_dist = abs(Decimal(str(entry_price)) - Decimal(str(stop_loss_price)))
            
            if price_dist == 0: return 0.0, {}
            
            raw_size = float(risk_amt / price_dist)
            
            # Arredondamento simples para lote mínimo (0.01)
            final_size = max(0.01, round(raw_size, 2))
            
            return final_size, {'risk_amt': float(risk_amt)}

    def register_trade_result(self, strategy_id: str, pnl: float, commission: float = 0.0, fees: float = 0.0) -> None:
        net_pnl = Decimal(str(pnl)) + Decimal(str(commission)) + Decimal(str(fees))
        with self._state_lock:
            self._initialize_daily_state()
            self._daily_pnl += net_pnl
            self._daily_trades += 1
            # Update Equity (Simulado se nao vier do MT5)
            self._current_equity += net_pnl

    def check_circuit_breakers(self) -> List[Dict[str, Any]]:
        triggered = []
        with self._state_lock:
            if self._current_drawdown >= self._max_drawdown_pct:
                triggered.append({'type': 'MAX_DRAWDOWN', 'action': 'STOP_ALL_TRADING'})
                try:
                    self._event_bus.publish('RISK_LIMIT_REACHED', {'type': 'MAX_DRAWDOWN'})
                except: pass
        return triggered

    def get_risk_metrics(self) -> Dict[str, Any]:
        with self._state_lock:
            return {
                'daily_metrics': {'pnl': float(self._daily_pnl)},
                'drawdown_metrics': {'current': float(self._current_drawdown * 100), 'maximum': float(self._max_drawdown * 100)}
            }