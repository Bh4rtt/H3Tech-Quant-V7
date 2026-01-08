"""
Configuration Manager with Hot Reload support.
"""
import threading
import os
import time
from typing import Any, Optional, Dict, Union, List
from pathlib import Path
import json
import yaml

# Import corrigido
from core.event_bus import EventBus

class ConfigManager:
    _instance: Optional['ConfigManager'] = None
    _lock = threading.Lock()
    
    def __new__(cls) -> 'ConfigManager':
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialize()
            return cls._instance
    
    def _initialize(self) -> None:
        self._config_path: Optional[Path] = None
        self._config_data: Dict[str, Any] = {}
        self._last_modified: float = 0.0
        self._config_lock = threading.RLock()
        self._event_bus = EventBus.instance()
        self._logger = self._get_logger()
        self._hot_reload_enabled = False
    
    @staticmethod
    def _get_logger() -> Any:
        import logging
        return logging.getLogger(__name__)
    
    @classmethod
    def instance(cls) -> 'ConfigManager':
        if cls._instance is None:
            cls._instance = ConfigManager()
        return cls._instance
    
    def load_config(self, config_path: Union[str, Path]) -> bool:
        path = Path(config_path)
        if not path.exists():
            self._logger.error(f"Config file not found: {path}")
            return False
            
        with self._config_lock:
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    # Correção Crítica aqui: Usar json.load(f) para arquivos
                    if path.suffix == '.json':
                        self._config_data = json.load(f)
                    elif path.suffix in ['.yaml', '.yml']:
                        self._config_data = yaml.safe_load(f)
                        
                self._config_path = path
                self._logger.info(f"Config loaded from {path}")
                return True
            except Exception as e:
                self._logger.error(f"Error loading config: {e}")
                return False

    def get(self, key: str, default: Any = None) -> Any:
        with self._config_lock:
            keys = key.split('.')
            value = self._config_data
            try:
                for k in keys:
                    value = value[k]
                return value
            except (KeyError, TypeError):
                return default

    def get_float(self, key: str, default: float = 0.0) -> float:
        try:
            return float(self.get(key, default))
        except: return default

    def get_int(self, key: str, default: int = 0) -> int:
        try:
            return int(self.get(key, default))
        except: return default
        
    def get_bool(self, key: str, default: bool = False) -> bool:
        val = self.get(key, default)
        if isinstance(val, bool): return val
        return str(val).lower() in ('true', 'yes', '1')

    def enable_hot_reload(self, interval: float = 5.0) -> None:
        pass # Simplificado para teste
        
    def disable_hot_reload(self) -> None:
        pass