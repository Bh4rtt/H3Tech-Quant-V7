"""
Event Bus - The Central Nervous System of H3Tech V7.
"""

import threading
import logging
from typing import Dict, List, Callable, Any
from enum import Enum

# --- DEFINIÇÃO DE TIPOS (Isso corrige o erro de importação) ---
class EventType(Enum):
    MARKET_REGIME_CHANGED = "MARKET_REGIME_CHANGED"
    ORDER_EXECUTED = "ORDER_EXECUTED"
    RISK_ALERT = "RISK_ALERT"
    KILL_SWITCH_TRIGGERED = "KILL_SWITCH_TRIGGERED"
    SYSTEM_STATUS = "SYSTEM_STATUS"

class Event:
    """Classe de Evento padrão para transporte de dados."""
    def __init__(self, event_type: Any, data: Dict[str, Any] = None):
        # Aceita tanto Enum quanto string para flexibilidade
        self.type = event_type if isinstance(event_type, str) else event_type.value
        self.data = data or {}
        
    def __str__(self):
        return f"Event({self.type}, {self.data})"

# --- O BARRAMENTO ---
class EventBus:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialize()
            return cls._instance

    def _initialize(self):
        self._subscribers: Dict[str, List[Callable]] = {}
        self._lock = threading.RLock()
        self._logger = logging.getLogger("H3Tech.Bus")

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = EventBus()
        return cls._instance

    def subscribe(self, event_type: Any, callback: Callable):
        """Inscreve uma função para ouvir um tipo de evento."""
        # Normaliza para string
        e_type = event_type.value if isinstance(event_type, Enum) else str(event_type)
        
        with self._lock:
            if e_type not in self._subscribers:
                self._subscribers[e_type] = []
            self._subscribers[e_type].append(callback)
            # self._logger.debug(f"Novo subscriber para {e_type}")

    def publish(self, event_obj_or_type: Any, data: Dict = None):
        """
        Publica um evento para todos os ouvintes.
        Aceita (Event) OU (str, dict).
        """
        # Normalização de entrada
        if isinstance(event_obj_or_type, Event):
            e_type = event_obj_or_type.type
            e_data = event_obj_or_type.data
        else:
            e_type = event_obj_or_type
            e_data = data or {}
            # Se for Enum, pega o value
            if isinstance(e_type, Enum):
                e_type = e_type.value

        with self._lock:
            if e_type in self._subscribers:
                for callback in self._subscribers[e_type]:
                    try:
                        # O Callback pode esperar (Event) ou (dict)
                        # Vamos mandar o dicionário 'data' que é mais comum
                        # Se precisar do objeto Event, ajustamos aqui
                        callback(e_data) 
                    except Exception as e:
                        self._logger.error(f"Erro no callback do evento {e_type}: {e}")

    def get_subscriber_count(self, event_type: str) -> int:
        return len(self._subscribers.get(event_type, []))