"""
Hierarchical Kill Switch for emergency control of trading operations.

This module implements a granular kill switch system that allows for
progressive shutdown of trading activities based on severity levels.
"""

import threading
from enum import Enum, auto
# CORREÇÃO 1: Adicionado 'Any' aqui
from typing import Dict, Optional, Set, Any

class KillLevel(Enum):
    """
    Hierarchical kill levels for emergency control.
    """
    NONE = auto()
    STRATEGY_ONLY = auto()
    SYMBOL_HALT = auto()
    SYSTEM_HALT = auto()
    
    def __str__(self) -> str:
        return self.name
    
    @property
    def description(self) -> str:
        descriptions = {
            KillLevel.NONE: "Normal operation - all trading allowed",
            KillLevel.STRATEGY_ONLY: "Pause new entries - continue management",
            KillLevel.SYMBOL_HALT: "Complete halt for specific symbols",
            KillLevel.SYSTEM_HALT: "Complete system shutdown - cancel all orders",
        }
        return descriptions.get(self, "Unknown level")


class KillSwitch:
    """
    Singleton kill switch for hierarchical emergency control.
    """
    
    _instance: Optional['KillSwitch'] = None
    _lock = threading.Lock()
    
    def __new__(cls) -> 'KillSwitch':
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
        # CORREÇÃO 2: Caminho corrigido (sem h3tech_v7)
        from core.event_bus import EventBus
        return EventBus.instance()
    
    @classmethod
    def instance(cls) -> 'KillSwitch':
        if cls._instance is None:
            cls._instance = KillSwitch()
        return cls._instance
    
    def set_level(self, level: KillLevel) -> None:
        if not isinstance(level, KillLevel):
            raise ValueError(f"Invalid kill level: {level}")
        
        with self._state_lock:
            old_level = self._level
            self._level = level
            
            if old_level != level:
                self._logger.warning(
                    f"Kill switch level changed: {old_level} -> {level}"
                )
                try:
                    self._event_bus.publish(
                        'KILL_SWITCH_LEVEL_CHANGED',
                        {'old_level': str(old_level), 'new_level': str(level)}
                    )
                except Exception as e:
                    self._logger.error(f"Failed to publish kill switch event: {e}")
    
    def get_level(self) -> KillLevel:
        with self._state_lock:
            return self._level
    
    def halt_symbol(self, symbol: str) -> None:
        with self._state_lock:
            if symbol not in self._halted_symbols:
                self._halted_symbols.add(symbol)
                self._logger.warning(f"Symbol halted: {symbol}")
                try:
                    self._event_bus.publish(
                        'SYMBOL_HALTED',
                        {'symbol': symbol, 'level': str(self._level)}
                    )
                except Exception as e:
                    self._logger.error(f"Failed to publish symbol halt event: {e}")
    
    def resume_symbol(self, symbol: str) -> None:
        with self._state_lock:
            if symbol in self._halted_symbols:
                self._halted_symbols.remove(symbol)
                self._logger.info(f"Symbol resumed: {symbol}")
                try:
                    self._event_bus.publish(
                        'SYMBOL_RESUMED',
                        {'symbol': symbol, 'level': str(self._level)}
                    )
                except Exception as e:
                    self._logger.error(f"Failed to publish symbol resume event: {e}")
    
    def is_symbol_halted(self, symbol: str) -> bool:
        with self._state_lock:
            return symbol in self._halted_symbols
    
    def can_trade(self, symbol: Optional[str] = None) -> bool:
        with self._state_lock:
            # Level 1: SYSTEM_HALT
            if self._level == KillLevel.SYSTEM_HALT:
                return False
            
            # Level 2: Symbol specific halt
            if symbol and symbol in self._halted_symbols:
                return False
            
            # Level 3: SYMBOL_HALT generic check
            if self._level == KillLevel.SYMBOL_HALT:
                if symbol is None:
                    return False
                return True # Assuming symbol is not in halted_symbols list checked above
            
            # Level 4: STRATEGY_ONLY (New entries blocked logic depends on strategy impl)
            if self._level == KillLevel.STRATEGY_ONLY:
                # Usually returns False for NEW trades
                return False
            
            return True

    def reset(self) -> None:
        with self._state_lock:
            old_level = self._level
            self._level = KillLevel.NONE
            self._halted_symbols.clear()
            self._logger.info("Kill switch reset to NONE")