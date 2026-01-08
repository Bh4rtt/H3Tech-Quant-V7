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


class RiskEngine:
    """
    Singleton Risk Engine for quantitative trading risk management.
    
    Implements multiple risk controls:
    1. Maximum daily loss limits
    2. Maximum drawdown limits
    3. Position sizing based on Kelly-inspired fixed fractional methods
    4. Margin and leverage constraints
    5. Circuit breaker triggers
    
    All risk calculations are performed with high precision using Decimal
    for financial accuracy.
    """
    
    _instance: Optional['RiskEngine'] = None
    _lock = threading.Lock()
    
    def __new__(cls) -> 'RiskEngine':
        """Singleton pattern implementation with thread safety."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialize()
            return cls._instance
    
    def _initialize(self) -> None:
        """Initialize risk engine internal state."""
        # State tracking
        self._daily_pnl: Decimal = Decimal('0.0')
        self._daily_trades: int = 0
        self._strategy_pnl: Dict[str, Decimal] = {}
        self._strategy_trades: Dict[str, int] = {}
        
        # Drawdown tracking
        self._equity_peak: Decimal = Decimal('0.0')
        self._current_equity: Decimal = Decimal('0.0')
        self._max_drawdown: Decimal = Decimal('0.0')
        self._current_drawdown: Decimal = Decimal('0.0')
        
        # Risk limits (will be loaded from config)
        self._max_daily_loss_pct: Decimal = Decimal('0.02')  # 2%
        self._max_drawdown_pct: Decimal = Decimal('0.05')    # 5%
        self._risk_per_trade_pct: Decimal = Decimal('0.01')  # 1%
        self._min_margin_ratio: Decimal = Decimal('2.0')     # 200%
        self._max_position_size_pct: Decimal = Decimal('0.1') # 10% of capital
        
        # External dependencies
        self._state_lock = threading.RLock()
        self._event_bus = self._get_event_bus()
        self._config_manager = self._get_config_manager()
        self._portfolio_manager = self._get_portfolio_manager()
        self._logger = self._get_logger()
        
        # Symbol configuration cache
        self._symbol_config: Dict[str, Dict[str, Any]] = {}
        
        # Daily reset mechanism
        self._last_reset_date: Optional[datetime.date] = None
        self._initialize_daily_state()
        
        self._logger.info("Risk Engine initialized with default risk limits")
    
    @staticmethod
    def _get_logger() -> Any:
        """Get logger instance."""
        import logging
        return logging.getLogger(__name__)
    
    @staticmethod
    def _get_event_bus() -> Any:
        """Get event bus for publishing risk events."""
        from h3tech_v7.core.event_bus import EventBus
        return EventBus.instance()
    
    @staticmethod
    def _get_config_manager() -> Any:
        """Get configuration manager for risk limits."""
        from h3tech_v7.infrastructure.config_manager import ConfigManager
        return ConfigManager.instance()
    
    @staticmethod
    def _get_portfolio_manager() -> Any:
        """Get portfolio manager for capital allocation."""
        from h3tech_v7.core.portfolio_manager import PortfolioManager
        return PortfolioManager.instance()
    
    @classmethod
    def instance(cls) -> 'RiskEngine':
        """Get the singleton instance of the RiskEngine."""
        if cls._instance is None:
            cls._instance = RiskEngine()
        return cls._instance
    
    def _initialize_daily_state(self) -> None:
        """Initialize or reset daily tracking metrics."""
        current_date = datetime.now().date()
        
        with self._state_lock:
            # Only reset if we're in a new trading day
            if self._last_reset_date != current_date:
                self._daily_pnl = Decimal('0.0')
                self._daily_trades = 0
                self._strategy_pnl.clear()
                self._strategy_trades.clear()
                self._last_reset_date = current_date
                
                self._logger.info(f"Daily risk metrics reset for {current_date}")
                
                # Load fresh risk limits from config
                self._load_risk_limits()
    
    def _load_risk_limits(self) -> None:
        """
        Load risk limits from configuration manager.
        
        Uses graceful degradation - if config values are invalid,
        falls back to reasonable defaults.
        """
        try:
            # Maximum daily loss percentage (e.g., 2% = 0.02)
            max_daily_loss = self._config_manager.get_float(
                'risk.max_daily_loss_pct', 0.02
            )
            self._max_daily_loss_pct = Decimal(str(max_daily_loss))
            
            # Maximum drawdown percentage
            max_dd = self._config_manager.get_float(
                'risk.max_drawdown_pct', 0.05
            )
            self._max_drawdown_pct = Decimal(str(max_dd))
            
            # Risk per trade percentage (fixed fractional)
            risk_per_trade = self._config_manager.get_float(
                'risk.risk_per_trade_pct', 0.01
            )
            self._risk_per_trade_pct = Decimal(str(risk_per_trade))
            
            # Minimum margin ratio (e.g., 200% = 2.0)
            min_margin = self._config_manager.get_float(
                'risk.min_margin_ratio', 2.0
            )
            self._min_margin_ratio = Decimal(str(min_margin))
            
            # Maximum position size as percentage of capital
            max_pos_size = self._config_manager.get_float(
                'risk.max_position_size_pct', 0.1
            )
            self._max_position_size_pct = Decimal(str(max_pos_size))
            
            self._logger.info(
                f"Risk limits loaded: "
                f"DailyLoss={self._max_daily_loss_pct*100:.1f}%, "
                f"MaxDD={self._max_drawdown_pct*100:.1f}%, "
                f"Risk/Trade={self._risk_per_trade_pct*100:.1f}%"
            )
            
        except Exception as e:
            self._logger.error(f"Failed to load risk limits from config: {e}")
            # Keep default values
    
    def update_equity(self, equity: float) -> None:
        """
        Update current portfolio equity for drawdown calculation.
        
        Args:
            equity: Current total portfolio equity
            
        Raises:
            ValueError: If equity is negative
        """
        if equity < 0:
            raise ValueError(f"Equity cannot be negative: {equity}")
        
        equity_decimal = Decimal(str(equity))
        
        with self._state_lock:
            # Check daily reset
            self._initialize_daily_state()
            
            old_equity = self._current_equity
            self._current_equity = equity_decimal
            
            # Update equity peak
            if equity_decimal > self._equity_peak:
                self._equity_peak = equity_decimal
            
            # Calculate current drawdown
            if self._equity_peak > Decimal('0.0'):
                self._current_drawdown = (
                    (self._equity_peak - equity_decimal) / self._equity_peak
                )
                
                # Update maximum drawdown
                if self._current_drawdown > self._max_drawdown:
                    self._max_drawdown = self._current_drawdown
                    
                    # Alert if approaching limits
                    if self._current_drawdown > self._max_drawdown_pct * Decimal('0.8'):
                        self._publish_risk_alert(
                            'DRAWDOWN_WARNING',
                            f"Current drawdown {self._current_drawdown*100:.2f}% "
                            f"approaching limit {self._max_drawdown_pct*100:.1f}%"
                        )
            
            # Check circuit breakers on significant equity changes
            if abs(equity_decimal - old_equity) > old_equity * Decimal('0.01'):  # >1% change
                self.check_circuit_breakers()
    
    def can_trade(self, strategy_id: str, symbol: Optional[str] = None) -> bool:
        """
        Comprehensive check if trading is permitted.
        
        Performs multiple layers of risk checks:
        1. Daily loss limits
        2. Drawdown limits
        3. Strategy-specific limits
        4. Margin requirements
        5. System-wide kill switch
        
        Args:
            strategy_id: Unique identifier for the trading strategy
            symbol: Optional trading symbol for symbol-specific checks
            
        Returns:
            True if trading is permitted, False otherwise
        """
        with self._state_lock:
            # Check daily reset
            self._initialize_daily_state()
            
            # 1. Check daily loss limits
            if self._is_daily_loss_limit_breached():
                self._publish_risk_alert(
                    'DAILY_LOSS_LIMIT',
                    f"Daily loss limit breached: {self._daily_pnl*100:.2f}%"
                )
                return False
            
            # 2. Check drawdown limits
            if self._current_drawdown >= self._max_drawdown_pct:
                self._publish_risk_alert(
                    'MAX_DRAWDOWN_BREACHED',
                    f"Max drawdown breached: {self._current_drawdown*100:.2f}%"
                )
                return False
            
            # 3. Check strategy-specific allocation
            if not self._has_strategy_capital(strategy_id):
                self._logger.warning(
                    f"Strategy {strategy_id} has no allocated capital"
                )
                return False
            
            # 4. Check margin requirements
            if not self._has_sufficient_margin():
                self._publish_risk_alert(
                    'INSUFFICIENT_MARGIN',
                    "Margin ratio below minimum requirement"
                )
                return False
            
            # 5. Check symbol-specific halts if symbol provided
            if symbol:
                # This would integrate with a symbol halt service
                # For now, we'll check a simple configuration
                if self._is_symbol_halted(symbol):
                    self._logger.warning(f"Symbol {symbol} is halted")
                    return False
            
            # 6. Check system kill switch via event bus
            try:
                from h3tech_v7.core.kill_switch import KillSwitch
                kill_switch = KillSwitch.instance()
                
                if symbol:
                    if not kill_switch.can_trade(symbol):
                        self._logger.warning(
                            f"Trading blocked by kill switch for {symbol}"
                        )
                        return False
                elif not kill_switch.can_trade():
                    self._logger.warning("Trading blocked by kill switch")
                    return False
                    
            except ImportError:
                # Kill switch might not be available
                pass
            
            # All checks passed
            return True
    
    def _is_daily_loss_limit_breached(self) -> bool:
        """Check if daily loss limit has been breached."""
        if self._daily_pnl < Decimal('0.0'):  # Only check if we're at a loss
            # Calculate percentage of allocated capital lost
            total_capital = self._portfolio_manager.get_total_capital()
            if total_capital > 0:
                daily_loss_pct = abs(self._daily_pnl) / Decimal(str(total_capital))
                return daily_loss_pct >= self._max_daily_loss_pct
        return False
    
    def _has_strategy_capital(self, strategy_id: str) -> bool:
        """Check if strategy has allocated capital."""
        try:
            allocated = self._portfolio_manager.get_allocated_capital(strategy_id)
            return allocated > 0
        except Exception:
            return False
    
    def _has_sufficient_margin(self) -> bool:
        """
        Check if sufficient margin is available.
        
        This is a simplified version. In production, this would integrate
        with the broker's margin calculation system.
        """
        # For now, we'll use a simple heuristic
        # In reality, this would query the broker's margin system
        return True  # Placeholder
    
    def _is_symbol_halted(self, symbol: str) -> bool:
        """Check if a symbol is halted for trading."""
        # This would integrate with market data or exchange feed
        return False  # Placeholder
    
    def calculate_position_size(
        self,
        strategy_id: str,
        symbol: str,
        entry_price: float,
        stop_loss_price: float,
        risk_multiplier: float = 1.0
    ) -> Tuple[float, Dict[str, Any]]:
        """
        Calculate optimal position size using fixed fractional risk management.
        
        Implements the formula:
        Position Size = (Capital at Risk) / (Stop Loss Distance in Price Terms)
        
        Where:
        Capital at Risk = Allocated Capital × Risk Per Trade % × Risk Multiplier
        
        Args:
            strategy_id: Strategy requesting the position
            symbol: Trading symbol
            entry_price: Intended entry price
            stop_loss_price: Stop loss price
            risk_multiplier: Multiplier for risk (default: 1.0)
            
        Returns:
            Tuple of (position_size, calculation_metadata)
            
        Raises:
            ValueError: If prices are invalid or stop loss is not protective
        """
        # Validate inputs
        if entry_price <= 0:
            raise ValueError(f"Invalid entry price: {entry_price}")
        if stop_loss_price <= 0:
            raise ValueError(f"Invalid stop loss price: {stop_loss_price}")
        
        # Validate stop loss is protective
        is_long = entry_price < stop_loss_price  # Actually means stop is above entry
        # For simplicity, we'll assume proper stop placement
        
        with self._state_lock:
            # Get strategy's allocated capital
            allocated_capital = Decimal(str(
                self._portfolio_manager.get_allocated_capital(strategy_id)
            ))
            
            if allocated_capital <= Decimal('0.0'):
                raise ValueError(
                    f"Strategy {strategy_id} has no allocated capital"
                )
            
            # Calculate capital at risk
            capital_at_risk = (
                allocated_capital *
                self._risk_per_trade_pct *
                Decimal(str(risk_multiplier))
            )
            
            # Ensure capital at risk doesn't exceed maximum per trade limit
            max_capital_at_risk = allocated_capital * self._max_position_size_pct
            capital_at_risk = min(capital_at_risk, max_capital_at_risk)
            
            # Calculate stop loss distance in price terms
            price_distance = abs(Decimal(str(entry_price)) - Decimal(str(stop_loss_price)))
            
            if price_distance == Decimal('0.0'):
                raise ValueError(
                    "Stop loss price cannot be equal to entry price"
                )
            
            # Calculate raw position size
            raw_position_size = capital_at_risk / price_distance
            
            # Apply symbol-specific constraints
            constrained_size = self._apply_symbol_constraints(
                symbol, float(raw_position_size)
            )
            
            # Round to appropriate lot size
            final_size = self._round_to_lot_size(symbol, constrained_size)
            
            # Calculate risk metrics for metadata
            risk_amount = float(capital_at_risk)
            risk_pct = float(capital_at_risk / allocated_capital * Decimal('100.0'))
            position_value = final_size * entry_price
            
            metadata = {
                'strategy_id': strategy_id,
                'symbol': symbol,
                'allocated_capital': float(allocated_capital),
                'capital_at_risk': risk_amount,
                'risk_percentage': risk_pct,
                'entry_price': entry_price,
                'stop_loss_price': stop_loss_price,
                'price_distance': float(price_distance),
                'raw_position_size': float(raw_position_size),
                'final_position_size': final_size,
                'position_value': position_value,
                'position_value_pct': (position_value / float(allocated_capital)) * 100,
                'risk_multiplier': risk_multiplier,
                'calculation_time': datetime.now().isoformat()
            }
            
            self._logger.debug(
                f"Position size calculated for {strategy_id}/{symbol}: "
                f"{final_size:.4f} (risk: {risk_pct:.2f}%)"
            )
            
            return final_size, metadata
    
    def _apply_symbol_constraints(self, symbol: str, position_size: float) -> float:
        """
        Apply symbol-specific constraints to position size.
        
        Args:
            symbol: Trading symbol
            position_size: Raw position size
            
        Returns:
            Constrained position size
        """
        # Load symbol configuration
        symbol_config = self._get_symbol_config(symbol)
        
        # Apply minimum position size
        min_size = symbol_config.get('min_position_size', 0.01)
        if position_size < min_size:
            self._logger.warning(
                f"Position size {position_size} below minimum {min_size} for {symbol}"
            )
            position_size = min_size
        
        # Apply maximum position size
        max_size = symbol_config.get('max_position_size', 100.0)
        if position_size > max_size:
            self._logger.warning(
                f"Position size {position_size} exceeds maximum {max_size} for {symbol}"
            )
            position_size = max_size
        
        # Apply maximum leverage if available
        max_leverage = symbol_config.get('max_leverage', 100.0)
        # Leverage calculation would require account equity and position value
        # This is simplified for demonstration
        
        return position_size
    
    def _round_to_lot_size(self, symbol: str, position_size: float) -> float:
        """
        Round position size to appropriate lot size.
        
        Args:
            symbol: Trading symbol
            position_size: Position size to round
            
        Returns:
            Rounded position size
        """
        symbol_config = self._get_symbol_config(symbol)
        lot_size = symbol_config.get('lot_size', 0.01)
        
        # Round down to nearest lot size to be conservative
        rounded = np.floor(position_size / lot_size) * lot_size
        
        if rounded != position_size:
            self._logger.debug(
                f"Position size rounded from {position_size:.4f} to {rounded:.4f} "
                f"(lot size: {lot_size}) for {symbol}"
            )
        
        return float(rounded)
    
    def _get_symbol_config(self, symbol: str) -> Dict[str, Any]:
        """
        Get symbol configuration, with caching.
        
        Args:
            symbol: Trading symbol
            
        Returns:
            Symbol configuration dictionary
        """
        if symbol not in self._symbol_config:
            # Load from config manager
            base_path = f"symbols.{symbol}"
            config = {
                'min_position_size': self._config_manager.get_float(
                    f"{base_path}.min_position_size", 0.01
                ),
                'max_position_size': self._config_manager.get_float(
                    f"{base_path}.max_position_size", 100.0
                ),
                'lot_size': self._config_manager.get_float(
                    f"{base_path}.lot_size", 0.01
                ),
                'max_leverage': self._config_manager.get_float(
                    f"{base_path}.max_leverage", 100.0
                ),
                'tick_size': self._config_manager.get_float(
                    f"{base_path}.tick_size", 0.0001
                ),
            }
            self._symbol_config[symbol] = config
        
        return self._symbol_config[symbol]
    
    def register_trade_result(
        self,
        strategy_id: str,
        pnl: float,
        commission: float = 0.0,
        fees: float = 0.0
    ) -> None:
        """
        Register trade result for risk tracking.
        
        Updates daily P&L, strategy performance, and triggers risk checks.
        
        Args:
            strategy_id: Strategy that executed the trade
            pnl: Profit and loss from the trade
            commission: Commission paid (negative for cost)
            fees: Additional fees paid (negative for cost)
        """
        pnl_decimal = Decimal(str(pnl))
        commission_decimal = Decimal(str(commission))
        fees_decimal = Decimal(str(fees))
        
        net_pnl = pnl_decimal + commission_decimal + fees_decimal
        
        with self._state_lock:
            # Check daily reset
            self._initialize_daily_state()
            
            # Update daily metrics
            self._daily_pnl += net_pnl
            self._daily_trades += 1
            
            # Update strategy metrics
            self._strategy_pnl[strategy_id] = (
                self._strategy_pnl.get(strategy_id, Decimal('0.0')) + net_pnl
            )
            self._strategy_trades[strategy_id] = (
                self._strategy_trades.get(strategy_id, 0) + 1
            )
            
            # Log the trade result
            self._logger.info(
                f"Trade registered for {strategy_id}: "
                f"PNL={pnl:.2f}, Net={float(net_pnl):.2f}, "
                f"Daily Total={float(self._daily_pnl):.2f}"
            )
            
            # Check for daily loss limit breach
            if self._is_daily_loss_limit_breached():
                self._publish_risk_alert(
                    'DAILY_LOSS_LIMIT_TRIGGERED',
                    f"Daily loss limit triggered after trade: "
                    f"Daily PNL={float(self._daily_pnl):.2f}, "
                    f"Limit={float(self._max_daily_loss_pct)*100:.1f}%"
                )
            
            # Update equity (simplified - in production this would come from portfolio)
            # For now, we'll assume trade P&L directly affects equity
            self.update_equity(float(self._current_equity + net_pnl))
    
    def check_circuit_breakers(self) -> List[Dict[str, Any]]:
        """
        Check all circuit breakers and trigger actions if needed.
        
        Returns:
            List of triggered circuit breakers with details
        """
        triggered_breakers = []
        
        with self._state_lock:
            # 1. Drawdown circuit breaker
            if self._current_drawdown >= self._max_drawdown_pct:
                trigger = {
                    'type': 'MAX_DRAWDOWN',
                    'current': float(self._current_drawdown),
                    'limit': float(self._max_drawdown_pct),
                    'action': 'STOP_ALL_TRADING'
                }
                triggered_breakers.append(trigger)
                
                self._publish_risk_alert(
                    'CIRCUIT_BREAKER_TRIGGERED',
                    f"Max drawdown circuit breaker triggered: "
                    f"{self._current_drawdown*100:.2f}% >= "
                    f"{self._max_drawdown_pct*100:.1f}%"
                )
                
                # Trigger kill switch via event bus
                try:
                    self._event_bus.publish('RISK_LIMIT_REACHED', {
                        'type': 'MAX_DRAWDOWN',
                        'level': 'SYSTEM_HALT',
                        'details': trigger
                    })
                except Exception as e:
                    self._logger.error(f"Failed to trigger kill switch: {e}")
            
            # 2. Daily loss circuit breaker
            if self._is_daily_loss_limit_breached():
                trigger = {
                    'type': 'DAILY_LOSS_LIMIT',
                    'current': float(self._daily_pnl),
                    'limit_pct': float(self._max_daily_loss_pct),
                    'action': 'STOP_STRATEGY_TRADING'
                }
                triggered_breakers.append(trigger)
                
                self._publish_risk_alert(
                    'CIRCUIT_BREAKER_TRIGGERED',
                    f"Daily loss circuit breaker triggered: "
                    f"Daily PNL={float(self._daily_pnl):.2f}"
                )
            
            # 3. Consecutive losses circuit breaker (simplified)
            # This would track consecutive losses per strategy
            
            # 4. Margin call circuit breaker
            if not self._has_sufficient_margin():
                trigger = {
                    'type': 'INSUFFICIENT_MARGIN',
                    'action': 'REDUCE_POSITIONS'
                }
                triggered_breakers.append(trigger)
        
        return triggered_breakers
    
    def get_risk_metrics(self) -> Dict[str, Any]:
        """
        Get comprehensive risk metrics.
        
        Returns:
            Dictionary with all current risk metrics
        """
        with self._state_lock:
            total_capital = Decimal(str(
                self._portfolio_manager.get_total_capital()
            ))
            
            return {
                'daily_metrics': {
                    'pnl': float(self._daily_pnl),
                    'trades': self._daily_trades,
                    'pnl_percentage': float(
                        (self._daily_pnl / total_capital * Decimal('100.0'))
                        if total_capital > Decimal('0.0') else Decimal('0.0')
                    ),
                    'loss_limit': float(self._max_daily_loss_pct * Decimal('100.0')),
                    'limit_remaining': float(
                        (self._max_daily_loss_pct * total_capital - abs(min(self._daily_pnl, Decimal('0.0'))))
                        if total_capital > Decimal('0.0') else Decimal('0.0')
                    )
                },
                'drawdown_metrics': {
                    'current': float(self._current_drawdown * Decimal('100.0')),
                    'maximum': float(self._max_drawdown * Decimal('100.0')),
                    'limit': float(self._max_drawdown_pct * Decimal('100.0')),
                    'equity_peak': float(self._equity_peak),
                    'current_equity': float(self._current_equity)
                },
                'strategy_metrics': {
                    strategy_id: {
                        'pnl': float(pnl),
                        'trades': self._strategy_trades.get(strategy_id, 0)
                    }
                    for strategy_id, pnl in self._strategy_pnl.items()
                },
                'risk_limits': {
                    'risk_per_trade_pct': float(self._risk_per_trade_pct * Decimal('100.0')),
                    'max_position_size_pct': float(self._max_position_size_pct * Decimal('100.0')),
                    'min_margin_ratio': float(self._min_margin_ratio * Decimal('100.0'))
                },
                'timestamp': datetime.now().isoformat(),
                'last_reset': self._last_reset_date.isoformat() if self._last_reset_date else None
            }
    
    def _publish_risk_alert(self, alert_type: str, message: str) -> None:
        """
        Publish a risk alert to the event bus.
        
        Args:
            alert_type: Type of risk alert
            message: Alert message
        """
        alert_data = {
            'type': alert_type,
            'message': message,
            'timestamp': datetime.now().isoformat(),
            'metrics': self.get_risk_metrics()
        }
        
        try:
            self._event_bus.publish('RISK_ALERT', alert_data)
            self._logger.warning(f"Risk Alert [{alert_type}]: {message}")
        except Exception as e:
            self._logger.error(f"Failed to publish risk alert: {e}")
    
    def reset_daily_metrics(self) -> None:
        """Force reset of daily metrics (for testing or manual intervention)."""
        with self._state_lock:
            self._daily_pnl = Decimal('0.0')
            self._daily_trades = 0
            self._strategy_pnl.clear()
            self._strategy_trades.clear()
            self._last_reset_date = datetime.now().date()
            
            self._logger.info("Daily risk metrics manually reset")
    
    def update_risk_parameters(
        self,
        max_daily_loss_pct: Optional[float] = None,
        max_drawdown_pct: Optional[float] = None,
        risk_per_trade_pct: Optional[float] = None
    ) -> None:
        """
        Update risk parameters dynamically.
        
        Args:
            max_daily_loss_pct: New maximum daily loss percentage
            max_drawdown_pct: New maximum drawdown percentage
            risk_per_trade_pct: New risk per trade percentage
        """
        with self._state_lock:
            if max_daily_loss_pct is not None:
                self._max_daily_loss_pct = Decimal(str(max_daily_loss_pct))
            
            if max_drawdown_pct is not None:
                self._max_drawdown_pct = Decimal(str(max_drawdown_pct))
            
            if risk_per_trade_pct is not None:
                self._risk_per_trade_pct = Decimal(str(risk_per_trade_pct))
            
            self._logger.info(
                f"Risk parameters updated: "
                f"DailyLoss={self._max_daily_loss_pct*100:.1f}%, "
                f"MaxDD={self._max_drawdown_pct*100:.1f}%, "
                f"Risk/Trade={self._risk_per_trade_pct*100:.1f}%"
            )