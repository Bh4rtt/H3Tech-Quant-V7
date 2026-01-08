"""
Event Bus implementation using Publish/Subscribe pattern.

This module provides a thread-safe Singleton event bus for decoupled communication
between system components (e.g., Strategy, Risk Manager, Execution Engine).
"""

import threading
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Set
from enum import Enum


class EventType(str, Enum):
    """Standard system event types."""
    RISK_LIMIT_REACHED = 'RISK_LIMIT_REACHED'
    ORDER_EXECUTED = 'ORDER_EXECUTED'
    POSITION_UPDATE = 'POSITION_UPDATE'
    MARKET_DATA_UPDATE = 'MARKET_DATA_UPDATE'
    SYSTEM_ERROR = 'SYSTEM_ERROR'
    KILL_SWITCH_TRIGGERED = 'KILL_SWITCH_TRIGGERED'
    STRATEGY_SIGNAL = 'STRATEGY_SIGNAL'


EventCallback = Callable[[Any], None]
"""Type alias for event callback functions."""


class EventBus:
    """
    Thread-safe Singleton Pub/Sub event bus.
    
    Components can subscribe to specific event types and receive notifications
    when events are published. Exceptions in listeners are caught and logged
    to prevent system failure.
    
    Example:
        >>> bus = EventBus.instance()
        >>> bus.subscribe(EventType.RISK_LIMIT_REACHED, risk_handler)
        >>> bus.publish(EventType.RISK_LIMIT_REACHED, {'symbol': 'BTCUSD'})
    """
    
    _instance: Optional['EventBus'] = None
    _lock = threading.Lock()
    
    def __new__(cls) -> 'EventBus':
        """Singleton pattern implementation with thread safety."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialize()
            return cls._instance
    
    def _initialize(self) -> None:
        """Initialize the event bus internal structures."""
        self._subscriptions: Dict[str, List[EventCallback]] = defaultdict(list)
        self._subscription_lock = threading.RLock()
        self._logger = self._get_logger()
    
    @staticmethod
    def _get_logger() -> Any:
        """Get logger instance. In production, replace with actual logging setup."""
        import logging
        return logging.getLogger(__name__)
    
    @classmethod
    def instance(cls) -> 'EventBus':
        """Get the singleton instance of the EventBus."""
        if cls._instance is None:
            cls._instance = EventBus()
        return cls._instance
    
    def subscribe(self, event_type: str, callback: EventCallback) -> None:
        """
        Subscribe a callback function to an event type.
        
        Args:
            event_type: The type of event to subscribe to
            callback: Function to call when event is published
        
        Raises:
            TypeError: If callback is not callable
        """
        if not callable(callback):
            raise TypeError(f"Callback must be callable, got {type(callback)}")
        
        with self._subscription_lock:
            if callback not in self._subscriptions[event_type]:
                self._subscriptions[event_type].append(callback)
                self._logger.debug(f"Subscribed to {event_type}")
    
    def unsubscribe(self, event_type: str, callback: EventCallback) -> bool:
        """
        Unsubscribe a callback from an event type.
        
        Args:
            event_type: The event type to unsubscribe from
            callback: The callback function to remove
        
        Returns:
            True if callback was removed, False if not found
        """
        with self._subscription_lock:
            if callback in self._subscriptions[event_type]:
                self._subscriptions[event_type].remove(callback)
                self._logger.debug(f"Unsubscribed from {event_type}")
                return True
        return False
    
    def publish(self, event_type: str, data: Any = None) -> None:
        """
        Publish an event to all subscribed listeners.
        
        If a listener raises an exception, it is caught and logged,
        but does not interrupt other listeners.
        
        Args:
            event_type: The type of event being published
            data: Optional data to pass to listeners
        """
        # Get a copy of callbacks to avoid modification during iteration
        with self._subscription_lock:
            callbacks = self._subscriptions[event_type][:]
        
        if not callbacks:
            self._logger.debug(f"No subscribers for event: {event_type}")
            return
        
        self._logger.debug(f"Publishing {event_type} to {len(callbacks)} subscribers")
        
        for callback in callbacks:
            try:
                callback(data)
            except Exception as e:
                self._logger.error(
                    f"Error in event listener for {event_type}: {str(e)}",
                    exc_info=True
                )
    
    def has_subscribers(self, event_type: str) -> bool:
        """
        Check if an event type has any subscribers.
        
        Args:
            event_type: The event type to check
        
        Returns:
            True if there are subscribers, False otherwise
        """
        with self._subscription_lock:
            return len(self._subscriptions[event_type]) > 0
    
    def get_subscriber_count(self, event_type: str) -> int:
        """
        Get the number of subscribers for an event type.
        
        Args:
            event_type: The event type to check
        
        Returns:
            Number of subscribers
        """
        with self._subscription_lock:
            return len(self._subscriptions[event_type])
    
    def clear_subscriptions(self, event_type: Optional[str] = None) -> None:
        """
        Clear subscriptions for a specific event type or all events.
        
        Args:
            event_type: If provided, clear only this event type.
                       If None, clear all subscriptions.
        """
        with self._subscription_lock:
            if event_type is None:
                self._subscriptions.clear()
                self._logger.debug("Cleared all subscriptions")
            elif event_type in self._subscriptions:
                del self._subscriptions[event_type]
                self._logger.debug(f"Cleared subscriptions for {event_type}")