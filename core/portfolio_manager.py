"""
Portfolio Manager for capital allocation between trading strategies.

This module manages the distribution of capital across multiple trading strategies,
ensuring proper allocation weights and providing real-time updates through the event system.
"""

import threading
from typing import Dict, Optional, Tuple, Any
from decimal import Decimal, ROUND_DOWN
import json


class PortfolioManager:
    """
    Manages capital allocation across trading strategies.
    
    Maintains allocation weights and actual capital amounts for each strategy,
    ensuring the total allocation does not exceed 100% of available capital.
    Emits events for allocation changes via the EventBus.
    
    Attributes:
        total_capital: Total available capital for allocation
        allocations: Dictionary mapping strategy_id to allocation weight (0-1)
        allocated_amounts: Dictionary mapping strategy_id to allocated capital amount
    """
    
    # Using a module-level singleton pattern
    _instance: Optional['PortfolioManager'] = None
    _lock = threading.Lock()
    
    def __new__(cls) -> 'PortfolioManager':
        """Singleton pattern implementation with thread safety."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialize()
            return cls._instance
    
    def _initialize(self) -> None:
        """Initialize portfolio manager internal state."""
        self._allocations: Dict[str, float] = {}
        self._allocated_amounts: Dict[str, Decimal] = {}
        self._total_capital: Decimal = Decimal('0.0')
        self._state_lock = threading.RLock()
        self._event_bus = self._get_event_bus()
        self._logger = self._get_logger()
    
    @staticmethod
    def _get_logger() -> Any:
        """Get logger instance."""
        import logging
        return logging.getLogger(__name__)
    
    @staticmethod
    def _get_event_bus() -> Any:
        """Get event bus for publishing allocation events."""
        # Import locally to avoid circular dependencies
        from h3tech_v7.core.event_bus import EventBus
        return EventBus.instance()
    
    @classmethod
    def instance(cls) -> 'PortfolioManager':
        """Get the singleton instance of the PortfolioManager."""
        if cls._instance is None:
            cls._instance = PortfolioManager()
        return cls._instance
    
    def set_total_capital(self, amount: float) -> None:
        """
        Set the total available capital for allocation.
        
        Args:
            amount: Total capital amount
            
        Raises:
            ValueError: If amount is negative
        """
        if amount < 0:
            raise ValueError(f"Total capital cannot be negative: {amount}")
        
        with self._state_lock:
            old_total = self._total_capital
            self._total_capital = Decimal(str(amount))
            
            # Recalculate allocated amounts based on new total
            self._recalculate_allocated_amounts()
            
            self._logger.info(
                f"Total capital updated: {old_total} -> {self._total_capital}"
            )
            
            # Publish capital update event
            self._publish_event('CAPITAL_UPDATED', {
                'old_total': float(old_total),
                'new_total': amount,
                'allocations': self._allocations.copy()
            })
    
    def get_total_capital(self) -> float:
        """
        Get the total available capital.
        
        Returns:
            Total capital as float
        """
        with self._state_lock:
            return float(self._total_capital)
    
    def update_allocation(self, strategy_id: str, weight: float) -> None:
        """
        Update allocation weight for a strategy.
        
        Args:
            strategy_id: Unique identifier for the strategy
            weight: Allocation weight between 0 and 1
            
        Raises:
            ValueError: If weight is not between 0 and 1
            ValueError: If total allocation would exceed 100%
        """
        if not 0 <= weight <= 1:
            raise ValueError(f"Allocation weight must be between 0 and 1: {weight}")
        
        with self._state_lock:
            # Calculate what the new total allocation would be
            current_total = sum(self._allocations.values())
            current_for_strategy = self._allocations.get(strategy_id, 0.0)
            new_total = current_total - current_for_strategy + weight
            
            if new_total > 1.0 + 1e-10:  # Small tolerance for floating point
                raise ValueError(
                    f"Total allocation would exceed 100%: {new_total*100:.2f}%"
                )
            
            old_weight = self._allocations.get(strategy_id)
            self._allocations[strategy_id] = weight
            
            # Recalculate allocated amounts
            self._recalculate_allocated_amounts()
            
            self._logger.info(
                f"Allocation updated for {strategy_id}: {old_weight} -> {weight}"
            )
            
            # Publish allocation update event
            self._publish_event('ALLOCATION_UPDATED', {
                'strategy_id': strategy_id,
                'old_weight': old_weight,
                'new_weight': weight,
                'allocated_amount': float(self._allocated_amounts.get(strategy_id, Decimal('0.0'))),
                'total_capital': float(self._total_capital)
            })
    
    def allocate_capital(self, strategy_id: str, amount: float) -> bool:
        """
        Allocate a specific capital amount to a strategy.
        
        This method adjusts the allocation weight based on the requested amount.
        
        Args:
            strategy_id: Unique identifier for the strategy
            amount: Capital amount to allocate
            
        Returns:
            True if allocation was successful, False otherwise
            
        Raises:
            ValueError: If amount is negative
        """
        if amount < 0:
            raise ValueError(f"Allocation amount cannot be negative: {amount}")
        
        with self._state_lock:
            if self._total_capital == Decimal('0.0'):
                self._logger.warning("Cannot allocate capital: total capital is zero")
                return False
            
            # Calculate required weight
            required_weight = float(Decimal(str(amount)) / self._total_capital)
            
            # Check if allocation is possible
            current_total = sum(self._allocations.values())
            current_for_strategy = self._allocations.get(strategy_id, 0.0)
            new_total = current_total - current_for_strategy + required_weight
            
            if new_total > 1.0 + 1e-10:
                self._logger.warning(
                    f"Cannot allocate {amount} to {strategy_id}: "
                    f"would exceed total capital"
                )
                return False
            
            # Update allocation
            old_amount = self._allocated_amounts.get(strategy_id, Decimal('0.0'))
            self._allocations[strategy_id] = required_weight
            self._allocated_amounts[strategy_id] = Decimal(str(amount))
            
            self._logger.info(
                f"Capital allocated to {strategy_id}: {float(old_amount)} -> {amount}"
            )
            
            # Publish capital allocation event
            self._publish_event('CAPITAL_ALLOCATED', {
                'strategy_id': strategy_id,
                'old_amount': float(old_amount),
                'new_amount': amount,
                'weight': required_weight
            })
            
            return True
    
    def get_allocated_capital(self, strategy_id: str) -> float:
        """
        Get the allocated capital amount for a strategy.
        
        Args:
            strategy_id: Unique identifier for the strategy
            
        Returns:
            Allocated capital amount, or 0 if strategy not found
        """
        with self._state_lock:
            amount = self._allocated_amounts.get(strategy_id, Decimal('0.0'))
            return float(amount)
    
    def get_allocation_weight(self, strategy_id: str) -> float:
        """
        Get the allocation weight for a strategy.
        
        Args:
            strategy_id: Unique identifier for the strategy
            
        Returns:
            Allocation weight (0-1), or 0 if strategy not found
        """
        with self._state_lock:
            return self._allocations.get(strategy_id, 0.0)
    
    def get_all_strategies(self) -> Dict[str, Tuple[float, float]]:
        """
        Get allocation information for all strategies.
        
        Returns:
            Dictionary mapping strategy_id to (weight, allocated_amount)
        """
        with self._state_lock:
            return {
                sid: (weight, float(self._allocated_amounts.get(sid, Decimal('0.0'))))
                for sid, weight in self._allocations.items()
            }
    
    def get_available_capital(self) -> float:
        """
        Get unallocated capital.
        
        Returns:
            Capital not yet allocated to any strategy
        """
        with self._state_lock:
            allocated_total = sum(
                float(amount) for amount in self._allocated_amounts.values()
            )
            return float(self._total_capital) - allocated_total
    
    def remove_strategy(self, strategy_id: str) -> bool:
        """
        Remove a strategy from allocation management.
        
        Args:
            strategy_id: Strategy to remove
            
        Returns:
            True if strategy was removed, False if not found
        """
        with self._state_lock:
            if strategy_id not in self._allocations:
                return False
            
            old_weight = self._allocations.pop(strategy_id)
            old_amount = self._allocated_amounts.pop(strategy_id, Decimal('0.0'))
            
            self._logger.info(f"Strategy removed: {strategy_id}")
            
            # Publish strategy removal event
            self._publish_event('STRATEGY_REMOVED', {
                'strategy_id': strategy_id,
                'old_weight': old_weight,
                'old_amount': float(old_amount)
            })
            
            return True
    
    def rebalance(self) -> None:
        """
        Rebalance allocated amounts based on current weights and total capital.
        
        This ensures allocated amounts match the current weights after
        changes to total capital or manual weight adjustments.
        """
        with self._state_lock:
            old_amounts = self._allocated_amounts.copy()
            self._recalculate_allocated_amounts()
            
            changes = {}
            for sid in self._allocations:
                old = old_amounts.get(sid, Decimal('0.0'))
                new = self._allocated_amounts.get(sid, Decimal('0.0'))
                if old != new:
                    changes[sid] = {'old': float(old), 'new': float(new)}
            
            if changes:
                self._logger.info(f"Portfolio rebalanced: {len(changes)} strategies updated")
                
                # Publish rebalance event
                self._publish_event('PORTFOLIO_REBALANCED', {
                    'changes': changes,
                    'total_capital': float(self._total_capital)
                })
    
    def _recalculate_allocated_amounts(self) -> None:
        """Recalculate allocated amounts based on weights and total capital."""
        for strategy_id, weight in self._allocations.items():
            amount = self._total_capital * Decimal(str(weight))
            # Round down to avoid over-allocation
            amount = amount.quantize(Decimal('0.01'), rounding=ROUND_DOWN)
            self._allocated_amounts[strategy_id] = amount
    
    def _publish_event(self, event_type: str, data: Dict[str, Any]) -> None:
        """Publish an event to the event bus with error handling."""
        try:
            self._event_bus.publish(event_type, data)
        except Exception as e:
            self._logger.error(f"Failed to publish event {event_type}: {e}")
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Serialize portfolio state to dictionary.
        
        Returns:
            Dictionary representation of portfolio state
        """
        with self._state_lock:
            return {
                'total_capital': float(self._total_capital),
                'allocations': self._allocations.copy(),
                'allocated_amounts': {
                    k: float(v) for k, v in self._allocated_amounts.items()
                },
                'available_capital': self.get_available_capital()
            }
    
    def from_dict(self, data: Dict[str, Any]) -> None:
        """
        Load portfolio state from dictionary.
        
        Args:
            data: Dictionary with portfolio state
            
        Raises:
            ValueError: If data format is invalid
        """
        try:
            with self._state_lock:
                self._total_capital = Decimal(str(data['total_capital']))
                self._allocations = data['allocations'].copy()
                
                # Recalculate amounts to ensure consistency
                self._recalculate_allocated_amounts()
                
                self._logger.info("Portfolio state loaded from dictionary")
                
                # Publish state loaded event
                self._publish_event('PORTFOLIO_STATE_LOADED', {
                    'total_capital': float(self._total_capital),
                    'strategy_count': len(self._allocations)
                })
                
        except (KeyError, ValueError, TypeError) as e:
            raise ValueError(f"Invalid portfolio data: {e}")