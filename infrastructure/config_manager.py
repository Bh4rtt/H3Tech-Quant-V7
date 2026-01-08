"""
Configuration Manager with Hot Reload support.

This module provides a singleton configuration manager that loads configuration
from YAML/JSON files, supports nested key access, and provides hot reload
capabilities with event notification.
"""

import threading
import os
import time
from typing import Any, Optional, Dict, Union, List
from pathlib import Path
import json
import yaml


class ConfigManager:
    """
    Singleton configuration manager with hot reload support.
    
    Loads configuration from YAML or JSON files, provides access to nested
    configuration values, and supports runtime reloading with event notification.
    
    Attributes:
        config_path: Path to the configuration file
        config_data: Loaded configuration data
        last_modified: Last modification time for change detection
    """
    
    _instance: Optional['ConfigManager'] = None
    _lock = threading.Lock()
    
    # Supported file extensions and their parsers
    _PARSERS = {
        '.json': json.load,
        '.yaml': yaml.safe_load,
        '.yml': yaml.safe_load,
    }
    
    def __new__(cls) -> 'ConfigManager':
        """Singleton pattern implementation with thread safety."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialize()
            return cls._instance
    
    def _initialize(self) -> None:
        """Initialize configuration manager internal state."""
        self._config_path: Optional[Path] = None
        self._config_data: Dict[str, Any] = {}
        self._last_modified: float = 0.0
        self._config_lock = threading.RLock()
        self._event_bus = self._get_event_bus()
        self._logger = self._get_logger()
        self._hot_reload_enabled = False
        self._hot_reload_thread: Optional[threading.Thread] = None
        self._hot_reload_stop = threading.Event()
    
    @staticmethod
    def _get_logger() -> Any:
        """Get logger instance."""
        import logging
        return logging.getLogger(__name__)
    
    @staticmethod
    def _get_event_bus() -> Any:
        """Get event bus for publishing configuration events."""
        # Import locally to avoid circular dependencies
        from h3tech_v7.core.event_bus import EventBus
        return EventBus.instance()
    
    @classmethod
    def instance(cls) -> 'ConfigManager':
        """Get the singleton instance of the ConfigManager."""
        if cls._instance is None:
            cls._instance = ConfigManager()
        return cls._instance
    
    def load_config(self, config_path: Union[str, Path]) -> bool:
        """
        Load configuration from a file.
        
        Supports JSON and YAML formats. Validates the file exists and is readable.
        
        Args:
            config_path: Path to configuration file
            
        Returns:
            True if configuration was loaded successfully, False otherwise
            
        Raises:
            FileNotFoundError: If configuration file does not exist
            ValueError: If file extension is not supported
        """
        path = Path(config_path)
        
        if not path.exists():
            raise FileNotFoundError(f"Configuration file not found: {config_path}")
        
        # Check file extension
        ext = path.suffix.lower()
        if ext not in self._PARSERS:
            raise ValueError(
                f"Unsupported configuration format: {ext}. "
                f"Supported formats: {list(self._PARSERS.keys())}"
            )
        
        with self._config_lock:
            try:
                # Read and parse file
                with open(path, 'r', encoding='utf-8') as f:
                    content = f.read()
                
                parser = self._PARSERS[ext]
                config_data = parser(content) if parser == json.load else parser(content)
                
                # Ensure we have a dictionary
                if not isinstance(config_data, dict):
                    self._logger.error(
                        f"Configuration file must contain a dictionary, got {type(config_data)}"
                    )
                    return False
                
                # Update state
                self._config_path = path
                self._config_data = config_data
                self._last_modified = path.stat().st_mtime
                
                self._logger.info(
                    f"Configuration loaded from {path}. "
                    f"Keys: {list(config_data.keys())}"
                )
                
                # Publish config loaded event
                self._publish_event('CONFIG_LOADED', {
                    'config_path': str(path),
                    'key_count': len(config_data)
                })
                
                return True
                
            except json.JSONDecodeError as e:
                self._logger.error(f"JSON parsing error in {path}: {e}")
                return False
            except yaml.YAMLError as e:
                self._logger.error(f"YAML parsing error in {path}: {e}")
                return False
            except Exception as e:
                self._logger.error(f"Error loading configuration from {path}: {e}")
                return False
    
    def get(self, key: str, default: Any = None) -> Any:
        """
        Get a configuration value using dot notation for nested keys.
        
        Example:
            config.get("risk.max_drawdown") gets value at config["risk"]["max_drawdown"]
        
        Args:
            key: Configuration key in dot notation
            default: Default value if key is not found
            
        Returns:
            Configuration value or default if not found
        """
        with self._config_lock:
            if not self._config_data:
                self._logger.warning("Configuration not loaded, returning default")
                return default
            
            # Split key by dots for nested access
            keys = key.split('.')
            value = self._config_data
            
            try:
                for k in keys:
                    if isinstance(value, dict) and k in value:
                        value = value[k]
                    else:
                        return default
                return value
            except (TypeError, AttributeError):
                # Handle cases where intermediate value is not a dictionary
                return default
    
    def get_int(self, key: str, default: int = 0) -> int:
        """
        Get configuration value as integer.
        
        Args:
            key: Configuration key in dot notation
            default: Default value if key is not found or not an integer
            
        Returns:
            Integer configuration value
        """
        value = self.get(key, default)
        try:
            return int(value)
        except (ValueError, TypeError):
            self._logger.warning(
                f"Configuration value for '{key}' is not an integer: {value}"
            )
            return default
    
    def get_float(self, key: str, default: float = 0.0) -> float:
        """
        Get configuration value as float.
        
        Args:
            key: Configuration key in dot notation
            default: Default value if key is not found or not a float
            
        Returns:
            Float configuration value
        """
        value = self.get(key, default)
        try:
            return float(value)
        except (ValueError, TypeError):
            self._logger.warning(
                f"Configuration value for '{key}' is not a float: {value}"
            )
            return default
    
    def get_bool(self, key: str, default: bool = False) -> bool:
        """
        Get configuration value as boolean.
        
        Args:
            key: Configuration key in dot notation
            default: Default value if key is not found or not a boolean
            
        Returns:
            Boolean configuration value
        """
        value = self.get(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in ('true', 'yes', '1', 'on')
        return bool(value)
    
    def get_list(self, key: str, default: Optional[List] = None) -> List:
        """
        Get configuration value as list.
        
        Args:
            key: Configuration key in dot notation
            default: Default value if key is not found or not a list
            
        Returns:
            List configuration value
        """
        if default is None:
            default = []
        
        value = self.get(key, default)
        if isinstance(value, list):
            return value
        
        self._logger.warning(
            f"Configuration value for '{key}' is not a list: {value}"
        )
        return default
    
    def set(self, key: str, value: Any) -> None:
        """
        Set a configuration value using dot notation.
        
        This updates the in-memory configuration but does not persist to disk.
        
        Args:
            key: Configuration key in dot notation
            value: Value to set
        """
        with self._config_lock:
            if not self._config_data:
                self._config_data = {}
            
            keys = key.split('.')
            config = self._config_data
            
            # Navigate to the parent dictionary
            for k in keys[:-1]:
                if k not in config:
                    config[k] = {}
                elif not isinstance(config[k], dict):
                    # Convert non-dict to dict, potentially losing data
                    self._logger.warning(
                        f"Overwriting non-dict value at '{k}' with dict"
                    )
                    config[k] = {}
                config = config[k]
            
            # Set the value
            old_value = config.get(keys[-1])
            config[keys[-1]] = value
            
            self._logger.debug(f"Configuration set: {key} = {value}")
            
            # Publish config updated event
            self._publish_event('CONFIG_UPDATED_IN_MEMORY', {
                'key': key,
                'old_value': old_value,
                'new_value': value
            })
    
    def reload(self) -> bool:
        """
        Reload configuration from disk.
        
        Checks if file has been modified since last load and reloads if necessary.
        
        Returns:
            True if configuration was reloaded, False if no changes or error
        """
        if not self._config_path:
            self._logger.warning("Cannot reload: no configuration file loaded")
            return False
        
        with self._config_lock:
            try:
                current_modified = self._config_path.stat().st_mtime
                
                if current_modified <= self._last_modified:
                    self._logger.debug("Configuration file not modified, skipping reload")
                    return False
                
                self._logger.info(
                    f"Configuration file modified, reloading from {self._config_path}"
                )
                
                # Backup current config
                old_config = self._config_data.copy()
                
                # Reload file
                success = self.load_config(self._config_path)
                
                if success:
                    # Publish config reloaded event
                    self._publish_event('CONFIG_RELOADED', {
                        'config_path': str(self._config_path),
                        'old_keys': list(old_config.keys()),
                        'new_keys': list(self._config_data.keys())
                    })
                    
                    return True
                else:
                    # Restore old config if reload failed
                    self._config_data = old_config
                    self._logger.error("Configuration reload failed, using previous config")
                    return False
                
            except Exception as e:
                self._logger.error(f"Error during configuration reload: {e}")
                return False
    
    def enable_hot_reload(self, interval: float = 5.0) -> None:
        """
        Enable automatic hot reload of configuration.
        
        Starts a background thread that periodically checks for configuration
        file changes and automatically reloads if changes are detected.
        
        Args:
            interval: Check interval in seconds (default: 5.0)
            
        Raises:
            RuntimeError: If no configuration file is loaded
        """
        if not self._config_path:
            raise RuntimeError("Cannot enable hot reload: no configuration file loaded")
        
        with self._config_lock:
            if self._hot_reload_enabled:
                self._logger.warning("Hot reload is already enabled")
                return
            
            self._hot_reload_enabled = True
            self._hot_reload_stop.clear()
            
            def hot_reload_worker():
                self._logger.info(f"Hot reload enabled, checking every {interval}s")
                
                while not self._hot_reload_stop.wait(interval):
                    if self._hot_reload_stop.is_set():
                        break
                    
                    try:
                        self.reload()
                    except Exception as e:
                        self._logger.error(f"Error in hot reload check: {e}")
            
            self._hot_reload_thread = threading.Thread(
                target=hot_reload_worker,
                name="ConfigHotReload",
                daemon=True
            )
            self._hot_reload_thread.start()
            
            self._logger.info("Configuration hot reload enabled")
    
    def disable_hot_reload(self) -> None:
        """Disable automatic hot reload of configuration."""
        with self._config_lock:
            if not self._hot_reload_enabled:
                return
            
            self._hot_reload_enabled = False
            self._hot_reload_stop.set()
            
            if self._hot_reload_thread and self._hot_reload_thread.is_alive():
                self._hot_reload_thread.join(timeout=2.0)
            
            self._hot_reload_thread = None
            self._logger.info("Configuration hot reload disabled")
    
    def save(self, path: Optional[Union[str, Path]] = None) -> bool:
        """
        Save current configuration to disk.
        
        Args:
            path: Path to save configuration (default: original path)
            
        Returns:
            True if save was successful, False otherwise
        """
        save_path = Path(path) if path else self._config_path
        
        if not save_path:
            self._logger.error("Cannot save: no configuration path specified")
            return False
        
        # Determine format from file extension
        ext = save_path.suffix.lower()
        if ext not in self._PARSERS:
            self._logger.error(f"Cannot save: unsupported file extension {ext}")
            return False
        
        with self._config_lock:
            try:
                # Create directory if it doesn't exist
                save_path.parent.mkdir(parents=True, exist_ok=True)
                
                with open(save_path, 'w', encoding='utf-8') as f:
                    if ext == '.json':
                        json.dump(self._config_data, f, indent=2, ensure_ascii=False)
                    else:  # YAML
                        yaml.dump(self._config_data, f, default_flow_style=False)
                
                # Update last modified time
                self._last_modified = save_path.stat().st_mtime
                
                self._logger.info(f"Configuration saved to {save_path}")
                
                # Publish config saved event
                self._publish_event('CONFIG_SAVED', {
                    'config_path': str(save_path),
                    'key_count': len(self._config_data)
                })
                
                return True
                
            except Exception as e:
                self._logger.error(f"Error saving configuration to {save_path}: {e}")
                return False
    
    def get_all(self) -> Dict[str, Any]:
        """
        Get entire configuration dictionary.
        
        Returns:
            Copy of the entire configuration dictionary
        """
        with self._config_lock:
            return self._config_data.copy()
    
    def _publish_event(self, event_type: str, data: Dict[str, Any]) -> None:
        """Publish an event to the event bus with error handling."""
        try:
            self._event_bus.publish(event_type, data)
        except Exception as e:
            self._logger.error(f"Failed to publish config event {event_type}: {e}")
    
    def __contains__(self, key: str) -> bool:
        """Check if a configuration key exists."""
        return self.get(key, None) is not None
    
    def __getitem__(self, key: str) -> Any:
        """Get configuration value using dictionary syntax."""
        value = self.get(key)
        if value is None:
            raise KeyError(f"Configuration key not found: {key}")
        return value
    
    @property
    def config_path(self) -> Optional[Path]:
        """Get the current configuration file path."""
        return self._config_path
    
    @property
    def is_loaded(self) -> bool:
        """Check if configuration is loaded."""
        with self._config_lock:
            return bool(self._config_data)