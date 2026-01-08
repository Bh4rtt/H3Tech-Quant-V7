"""
H3Tech V7 - Base Strategy (Abstract)
=====================================
Classe abstrata base para todas as estratégias de trading.
"""

import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from enum import Enum

# Imports Corrigidos e Diretos
from core.risk_engine import RiskEngine
from core.portfolio_manager import PortfolioManager
from core.brain import MarketRegimeDetector, RegimeMetrics
from core.event_bus import EventBus, Event, EventType
from adapters.mt5_adapter import MT5Adapter, OrderResult, OrderStatus

# ============================================================================
# DATACLASSES E ENUMS
# ============================================================================

class SignalType(Enum):
    """Tipos de sinal de trading"""
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"
    CLOSE = "CLOSE"

@dataclass
class TradingSignal:
    """Sinal de trading gerado pela estratégia"""
    timestamp: datetime
    signal_type: SignalType
    symbol: str
    confidence: float  # 0.0 a 1.0
    entry_price: float
    take_profit: float
    stop_loss: float
    size: float
    reason: str
    metadata: Dict[str, Any]

# ============================================================================
# CLASSE BASE ABSTRATA
# ============================================================================

class BaseStrategy(ABC):
    
    def __init__(
        self,
        name: str,
        symbol: str,
        magic_number: int,
        adapter: MT5Adapter,
        brain: MarketRegimeDetector,
        risk_engine: Optional[RiskEngine] = None,
        portfolio_manager: Optional[PortfolioManager] = None,
        event_bus: Optional[EventBus] = None,
        config: Dict[str, Any] = None,
        strategy_id: str = None # Compatibilidade
    ):
        # Ajuste para aceitar strategy_id ou name
        self.name = strategy_id if strategy_id else name
        self.strategy_id = self.name
        
        self.symbol = symbol
        self.magic_number = magic_number
        self.config = config or {}
        
        # Componentes principais
        self.adapter = adapter
        self.brain = brain
        self.risk_engine = risk_engine or RiskEngine.instance()
        self.portfolio_manager = portfolio_manager or PortfolioManager.instance()
        self.event_bus = event_bus or EventBus.instance()
        
        # Logger dedicado
        self.logger = logging.getLogger(f"H3Tech.Strat.{self.name}")
        
        # Estado interno
        self.is_active = True
        self.last_signal: Optional[TradingSignal] = None
        self.last_regime_metrics: Optional[RegimeMetrics] = None
        
        # Estatísticas
        self.stats = {
            'signals_generated': 0,
            'orders_executed': 0,
            'orders_rejected': 0,
            'positions_closed': 0,
        }
        
        # Subscrever eventos
        self._subscribe_to_events()
        
        self.logger.info(f"Estratégia '{self.name}' inicializada | Symbol: {symbol}")

    def _subscribe_to_events(self) -> None:
        """Subscreve aos eventos relevantes do EventBus"""
        # Exemplo de subscrição (pode ser expandido)
        pass

    def on_market_data(
        self,
        df: Any,  # pd.DataFrame
        current_price: float,
        regime_metrics: RegimeMetrics
    ) -> None:
        if not self.is_active:
            return
        
        try:
            self.last_regime_metrics = regime_metrics
            
            # Gerar sinal
            signal = self.generate_signal(df, regime_metrics)
            
            if signal:
                self.stats['signals_generated'] += 1
                self.last_signal = signal
                
                # Tentar executar
                if signal.signal_type in [SignalType.BUY, SignalType.SELL]:
                    self.try_execute_order(signal)
                elif signal.signal_type == SignalType.CLOSE:
                    self._close_positions()
                    
        except Exception as e:
            self.logger.error(f"Erro em on_market_data: {e}", exc_info=True)

    @abstractmethod
    def generate_signal(self, df: Any, regime_metrics: RegimeMetrics) -> Optional[TradingSignal]:
        pass

    def try_execute_order(self, signal: TradingSignal) -> bool:
        # VALIDAÇÃO 1: Consultar RiskEngine
        if not self.risk_engine.can_trade(self.name, signal.symbol):
            self.logger.warning(f"Ordem bloqueada pelo RiskEngine")
            self.stats['orders_rejected'] += 1
            return False
        
        # Construir ordem
        order = {
            'symbol': signal.symbol,
            'direction': signal.signal_type.value,
            'size': signal.size,
            'tp': signal.take_profit,
            'sl': signal.stop_loss,
            'magic': self.magic_number,
            'comment': f"{self.name}"
        }
        
        result = self.adapter.send_order(order)
        
        if result.status == OrderStatus.SUCCESS:
            self.logger.info(f"✓ Ordem Executada: {result.ticket}")
            self.stats['orders_executed'] += 1
            
            # Notificar Portfolio
            self.portfolio_manager.add_position({
                'strategy_name': self.name,
                'ticket': result.ticket,
                'symbol': signal.symbol,
                'direction': signal.signal_type.value,
                'size': result.volume_executed,
                'entry_price': result.price_executed
            })
            return True
        else:
            self.logger.error(f"✗ Falha na Ordem: {result.message}")
            return False

    def _close_positions(self) -> None:
        positions = self.portfolio_manager.get_positions(self.name)
        for pos in positions:
            self.adapter.close_position(pos['ticket'])
            self.portfolio_manager.remove_position(pos['ticket']) # Importante: remover do portfolio
            self.logger.info(f"Posição Fechada: {pos['ticket']}")

    def activate(self) -> None:
        self.is_active = True
        self.logger.info("ATIVADA")

    def deactivate(self) -> None:
        self.is_active = False
        self.logger.info("DESATIVADA")