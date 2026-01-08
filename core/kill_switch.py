"""
Hierarchical Kill Switch for emergency control of trading operations.

This module implements a granular kill switch system that allows for
progressive shutdown of trading activities based on severity levels.
"""

import threading
from enum import Enum, auto
from typing import Dict, Optional, Set


class KillLevel(Enum):
    """
    Hierarchical kill levels for emergency control.
    
    Levels:
        NONE: Normal operation, all trading allowed
        STRATEGY_ONLY: Pause new entries, continue position management
        SYMBOL_HALT: Complete halt for specific symbols
        SYSTEM_HALT: Complete system shutdown, cancel all orders
    """
    NONE = auto()
    STRATEGY_ONLY = auto()
    SYMBOL_HALT = auto()
    SYSTEM_HALT = auto()
    
    def __str__(self) -> str:
        return self.name
    
    @property
    def description(self) -> str:
        """Human-readable description of the kill level."""
        descriptions = {
            KillLevel.NONE: "Normal operation - all trading allowed",
            KillLevel.STRATEGY_ONLY: "Pause new entries - continue management",
            KillLevel.SYMBOL_HALT: "Complete halt for specific symbols",
            KillLevel.SYMBOL_HALT: "Complete system shutdown - cancel all orders",
        }
        return descriptions[self]


class KillSwitch:
    """
    Singleton kill switch for hierarchical emergency control.
    
    Provides granular control over trading activities with progressive
    shutdown capabilities. Thread-safe for concurrent access.
    
    Example:
        >>> ks = KillSwitch.instance()
        >>> ks.set_level(KillLevel.STRATEGY_ONLY)
        >>> ks.can_trade('BTCUSD')  # False for new trades
        >>> ks.halt_symbol('ETHUSD')
        >>> ks.can_trade('ETHUSD')  # False regardless of level
    """
    
    _instance: Optional['KillSwitch'] = None
    _lock = threading.Lock()
    
    def __new__(cls) -> 'KillSwitch':
        """Singleton pattern implementation with thread safety."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialize()
            return cls._instance
    
    def _initialize(self) -> None:
        """Initialize kill switch internal state."""
        self._level: KillLevel = KillLevel.NONE
        self._halted_symbols: Set[str] = set()
        self._state_lock = threading.RLock()
        self._logger = self._get_logger()
        self._event_bus = self._get_event_bus()
    
    @staticmethod
    def _get_logger() -> Any:
        """Get logger instance."""
        import logging
        return logging.getLogger(__name__)
    
    @staticmethod
    def _get_event_bus() -> Any:
        """Get event bus for publishing kill switch events."""
        # Import locally to avoid circular dependencies
        from h3tech_v7.core.event_bus import EventBus, EventType
        return EventBus.instance()
    
    @classmethod
    def instance(cls) -> 'KillSwitch':
        """Get the singleton instance of the KillSwitch."""
        if cls._instance is None:
            cls._instance = KillSwitch()
        return cls._instance
    
    def set_level(self, level: KillLevel) -> None:
        """
        Set the global kill switch level.
        
        Args:
            level: The new kill level to apply
        
        Raises:
            ValueError: If level is not a valid KillLevel
        """
        if not isinstance(level, KillLevel):
            raise ValueError(f"Invalid kill level: {level}")
        
        with self._state_lock:
            old_level = self._level
            self._level = level
            
            if old_level != level:
                self._logger.warning(
                    f"Kill switch level changed: {old_level} -> {level}"
                )
                
                # Publish event for system awareness
                try:
                    self._event_bus.publish(
                        'KILL_SWITCH_LEVEL_CHANGED',
                        {'old_level': old_level, 'new_level': level}
                    )
                except Exception as e:
                    self._logger.error(f"Failed to publish kill switch event: {e}")
    
    def get_level(self) -> KillLevel:
        """
        Get the current kill switch level.
        
        Returns:
            Current KillLevel
        """
        with self._state_lock:
            return self._level
    
    def halt_symbol(self, symbol: str) -> None:
        """
        Halt trading for a specific symbol.
        
        This overrides any global level - symbol will be halted even if
        global level is NONE.
        
        Args:
            symbol: Trading symbol to halt (e.g., 'BTCUSD')
        """
        with self._state_lock:
            if symbol not in self._halted_symbols:
                self._halted_symbols.add(symbol)
                self._logger.warning(f"Symbol halted: {symbol}")
                
                # Publish event
                try:
                    self._event_bus.publish(
                        'SYMBOL_HALTED',
                        {'symbol': symbol, 'level': self._level}
                    )
                except Exception as e:
                    self._logger.error(f"Failed to publish symbol halt event: {e}")
    
    def resume_symbol(self, symbol: str) -> None:
        """
        Resume trading for a previously halted symbol.
        
        Args:
            symbol: Trading symbol to resume
        """
        with self._state_lock:
            if symbol in self._halted_symbols:
                self._halted_symbols.remove(symbol)
                self._logger.info(f"Symbol resumed: {symbol}")
                
                # Publish event
                try:
                    self._event_bus.publish(
                        'SYMBOL_RESUMED',
                        {'symbol': symbol, 'level': self._level}
                    )
                except Exception as e:
                    self._logger.error(f"Failed to publish symbol resume event: {e}")
    
    def is_symbol_halted(self, symbol: str) -> bool:
        """
        Check if a specific symbol is halted.
        
        Args:
            symbol: Trading symbol to check
        
        Returns:
            True if symbol is halted, False otherwise
        """
        with self._state_lock:
            return symbol in self._halted_symbols
    
    def get_halted_symbols(self) -> Set[str]:
        """
        Get all currently halted symbols.
        
        Returns:
            Set of halted symbol strings
        """
        with self._state_lock:
            return self._halted_symbols.copy()
    
    def can_trade(self, symbol: Optional[str] = None) -> bool:
        """
        Determine if trading is allowed for a symbol based on current state.
        
        Logic:
        1. If SYSTEM_HALT: No trading allowed
        2. If symbol specifically halted: No trading allowed
        3. If SYMBOL_HALT and symbol not specified: No trading allowed
        4. If STRATEGY_ONLY: Only position management allowed (implementation-specific)
        5. If NONE: Trading allowed
        
        Args:
            symbol: Optional specific symbol to check. If None, checks global state.
        
        Returns:
            True if trading is allowed, False otherwise
        """
        with self._state_lock:
            # Level 1: SYSTEM_HALT - complete shutdown
            if self._level == KillLevel.SYSTEM_HALT:
                return False
            
            # Level 2: Symbol-specific halt (overrides everything)
            if symbol and symbol in self._halted_symbols:
                return False
            
            # Level 3: SYMBOL_HALT - requires specific symbol checks
            if self._level == KillLevel.SYMBOL_HALT:
                # If no symbol specified, we assume worst case
                if symbol is None:
                    return False
                # Specific symbol check already handled above
                # If we get here, symbol is not halted
                return True
            
            # Level 4: STRATEGY_ONLY - new entries not allowed
            # (Implementation depends on how caller distinguishes new vs management)
            if self._level == KillLevel.STRATEGY_ONLY:
                # Return False to prevent NEW trades
                # Position management logic should be handled by caller
                return False
            
            # Level 5: NONE - everything allowed
            return True
    
    def can_place_new_order(self, symbol: str) -> bool:
        """
        Specifically check if a new order can be placed for a symbol.
        
        Convenience method that combines kill level and symbol halt checks.
        
        Args:
            symbol: Trading symbol for the order
        
        Returns:
            True if new order placement is allowed
        """
        return self.can_trade(symbol)
    
    def can_manage_position(self, symbol: str) -> bool:
        """
        Check if position management is allowed for a symbol.
        
        Position management includes stops, profit taking, adjustments.
        
        Args:
            symbol: Trading symbol
        
        Returns:
            True if position management is allowed
        """
        with self._state_lock:
            # Position management is only disallowed on SYSTEM_HALT
            # or if symbol is specifically halted
            if self._level == KillLevel.SYSTEM_HALT:
                return False
            
            if symbol in self._halted_symbols:
                return False
            
            return True
    
    def reset(self) -> None:
        """Reset kill switch to normal operation and clear all halts."""
        with self._state_lock:
            old_level = self._level
            old_symbols = self._halted_symbols.copy()
            
            self._level = KillLevel.NONE
            self._halted_symbols.clear()
            
            self._logger.info(
                f"Kill switch reset. Level: {old_level} -> {self._level}, "
                f"Halted symbols cleared: {len(old_symbols)}"
            )
            
            # Publish reset event
            try:
                self._event_bus.publish('KILL_SWITCH_RESET', {
                    'old_level': old_level,
                    'old_symbols': list(old_symbols)
                })
            except Exception as e:
                self._logger.error(f"Failed to publish reset event: {e}")
    
    def get_status(self) -> Dict[str, any]:
        """
        Get complete kill switch status.
        
        Returns:
            Dictionary with current level, halted symbols, and trading status
        """
        with self._state_lock:
            return {
                'level': self._level,
                'level_description': self._level.description,
                'halted_symbols': list(self._halted_symbols),
                'halted_count': len(self._halted_symbols),
                'global_can_trade': self.can_trade(),
            }