"""
H3Tech V7 - Base Strategy (Abstract)
=====================================
Classe abstrata base para todas as estratégias de trading.

Responsabilidades:
- Integração automática com RiskEngine, PortfolioManager, EventBus e Adapter
- Gerenciamento do ciclo de vida de ordens
- Validação de risco antes de execução
- Escuta de eventos do Brain (mudança de regime)
- Template method pattern para lógica customizável

Author: H3Tech Quantitative Team
Created: 2025-01-06
"""

import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from enum import Enum

# Imports internos (assumindo estrutura H3Tech V7)
try:
    from ..core.risk_engine import RiskEngine
    from ..core.portfolio_manager import PortfolioManager
    from ..core.brain import MarketRegimeDetector, RegimeMetrics
    from ..core.event_bus import EventBus, Event, EventType
    from ..adapters.mt5_adapter import MT5Adapter, OrderResult, OrderStatus
except ImportError:
    # Fallback para desenvolvimento
    class RiskEngine:
        def can_trade(self, symbol: str, size: float) -> bool:
            return True
        def get_max_position_size(self, symbol: str) -> float:
            return 0.1
    
    class PortfolioManager:
        def add_position(self, position: Dict):
            pass
        def get_positions(self, strategy_name: str) -> List:
            return []
    
    class EventBus:
        def subscribe(self, event_type, callback):
            pass
        def publish(self, event):
            pass
    
    class EventType(Enum):
        MARKET_REGIME_CHANGED = "market_regime_changed"
        ORDER_EXECUTED = "order_executed"
        POSITION_CLOSED = "position_closed"
    
    class Event:
        def __init__(self, event_type, data):
            self.type = event_type
            self.data = data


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
    """
    Estratégia base abstrata com integração completa do sistema.
    
    Lifecycle de uma estratégia:
    1. __init__: Conecta aos singletons (RiskEngine, Portfolio, etc)
    2. subscribe_to_events: Escuta eventos do Brain
    3. on_market_data: Chamado a cada tick/candle
    4. generate_signal: Lógica da estratégia (abstrato)
    5. try_execute_order: Valida e executa com RiskEngine
    6. on_order_executed: Callback pós-execução
    7. on_position_closed: Callback pós-fechamento
    
    Exemplo de subclasse:
        class MyStrategy(BaseStrategy):
            def generate_signal(self, df, metrics):
                if metrics.score > 0.5:
                    return TradingSignal(...)
                return None
    """
    
    def __init__(
        self,
        name: str,
        symbol: str,
        magic_number: int,
        adapter: MT5Adapter,
        brain: MarketRegimeDetector,
        risk_engine: Optional[RiskEngine] = None,
        portfolio_manager: Optional[PortfolioManager] = None,
        event_bus: Optional[EventBus] = None
    ):
        """
        Inicializa a estratégia base.
        
        Args:
            name: Nome único da estratégia
            symbol: Símbolo a operar (ex: "EURUSD")
            magic_number: Magic number para identificar ordens
            adapter: Adapter do broker (MT5)
            brain: Detector de regime de mercado
            risk_engine: Motor de risco (opcional, usa singleton)
            portfolio_manager: Gerenciador de portfolio (opcional, usa singleton)
            event_bus: Barramento de eventos (opcional, cria novo)
        """
        self.name = name
        self.symbol = symbol
        self.magic_number = magic_number
        
        # Componentes principais
        self.adapter = adapter
        self.brain = brain
        self.risk_engine = risk_engine or RiskEngine()
        self.portfolio_manager = portfolio_manager or PortfolioManager()
        self.event_bus = event_bus or EventBus()
        
        # Logger dedicado
        self.logger = logging.getLogger(f"{__name__}.{name}")
        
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
        
        self.logger.info(
            f"Estratégia '{name}' inicializada | "
            f"Symbol: {symbol} | Magic: {magic_number}"
        )
    
    def _subscribe_to_events(self) -> None:
        """Subscreve aos eventos relevantes do EventBus"""
        self.event_bus.subscribe(
            EventType.MARKET_REGIME_CHANGED,
            self._on_regime_changed
        )
        
        self.event_bus.subscribe(
            EventType.ORDER_EXECUTED,
            self._on_order_executed_event
        )
        
        self.event_bus.subscribe(
            EventType.POSITION_CLOSED,
            self._on_position_closed_event
        )
        
        self.logger.debug("Subscrições de eventos configuradas")
    
    def _on_regime_changed(self, event: Event) -> None:
        """
        Callback para evento de mudança de regime.
        
        Estratégias podem sobrescrever para lógica customizada.
        """
        data = event.data
        
        self.logger.info(
            f"Mudança de regime detectada: "
            f"{data.get('previous_regime')} → {data.get('new_regime')} | "
            f"Score: {data.get('new_score'):.2f}"
        )
        
        # Hook para subclasses
        self.on_regime_changed(data)
    
    def _on_order_executed_event(self, event: Event) -> None:
        """Callback para evento de ordem executada"""
        if event.data.get('magic_number') == self.magic_number:
            self.on_order_executed(event.data)
    
    def _on_position_closed_event(self, event: Event) -> None:
        """Callback para evento de posição fechada"""
        if event.data.get('magic_number') == self.magic_number:
            self.on_position_closed(event.data)
    
    def on_market_data(
        self,
        df: Any,  # pd.DataFrame
        current_price: float,
        regime_metrics: RegimeMetrics
    ) -> None:
        """
        Método principal chamado a cada tick/candle.
        
        Args:
            df: DataFrame com histórico de candles
            current_price: Preço atual
            regime_metrics: Métricas do regime de mercado
        """
        if not self.is_active:
            return
        
        try:
            self.last_regime_metrics = regime_metrics
            
            # Gerar sinal (implementado pelas subclasses)
            signal = self.generate_signal(df, regime_metrics)
            
            if signal:
                self.stats['signals_generated'] += 1
                self.last_signal = signal
                
                self.logger.info(
                    f"Sinal gerado: {signal.signal_type.value} | "
                    f"Confidence: {signal.confidence:.2f} | "
                    f"Reason: {signal.reason}"
                )
                
                # Tentar executar
                if signal.signal_type in [SignalType.BUY, SignalType.SELL]:
                    self.try_execute_order(signal)
                elif signal.signal_type == SignalType.CLOSE:
                    self._close_positions()
                    
        except Exception as e:
            self.logger.error(f"Erro em on_market_data: {e}", exc_info=True)
    
    @abstractmethod
    def generate_signal(
        self,
        df: Any,
        regime_metrics: RegimeMetrics
    ) -> Optional[TradingSignal]:
        """
        Gera sinal de trading baseado nos dados e regime.
        
        DEVE SER IMPLEMENTADO PELAS SUBCLASSES.
        
        Args:
            df: DataFrame com histórico
            regime_metrics: Métricas do regime atual
            
        Returns:
            TradingSignal se houver sinal, None caso contrário
        """
        pass
    
    def try_execute_order(self, signal: TradingSignal) -> bool:
        """
        Tenta executar ordem com validação de risco.
        
        VALIDAÇÕES OBRIGATÓRIAS:
        1. Consultar RiskEngine.can_trade()
        2. Verificar limites de posição
        3. Validar parâmetros da ordem
        
        Args:
            signal: Sinal de trading a executar
            
        Returns:
            True se executou com sucesso, False caso contrário
        """
        self.logger.info(
            f"Tentando executar ordem: {signal.signal_type.value} "
            f"{signal.size} {signal.symbol}"
        )
        
        # VALIDAÇÃO 1: Consultar RiskEngine
        if not self.risk_engine.can_trade(signal.symbol, signal.size):
            self.logger.warning(
                f"Ordem bloqueada pelo RiskEngine | "
                f"Symbol: {signal.symbol} | Size: {signal.size}"
            )
            self.stats['orders_rejected'] += 1
            return False
        
        # VALIDAÇÃO 2: Verificar limite de posição
        max_size = self.risk_engine.get_max_position_size(signal.symbol)
        if signal.size > max_size:
            self.logger.warning(
                f"Tamanho da ordem ({signal.size}) excede máximo permitido ({max_size})"
            )
            signal.size = max_size
        
        # VALIDAÇÃO 3: Verificar posições existentes
        existing_positions = self.portfolio_manager.get_positions(self.name)
        if len(existing_positions) > 0:
            self.logger.info(
                f"Já existem {len(existing_positions)} posições abertas. "
                f"Avaliando se deve adicionar..."
            )
            # Subclasses podem sobrescrever _should_add_position
            if not self._should_add_position(existing_positions, signal):
                self.logger.info("Decisão: não adicionar posição")
                return False
        
        # Construir ordem para o adapter
        order = {
            'symbol': signal.symbol,
            'direction': signal.signal_type.value,
            'size': signal.size,
            'tp': signal.take_profit,
            'sl': signal.stop_loss,
            'magic': self.magic_number,
            'comment': f"{self.name}_{signal.reason[:20]}"
        }
        
        try:
            # Executar via adapter
            result = self.adapter.send_order(order)
            
            if result.status == OrderStatus.SUCCESS:
                self.logger.info(
                    f"✓ Ordem executada com sucesso | "
                    f"Ticket: #{result.ticket} | "
                    f"Preço: {result.price_executed} | "
                    f"Volume: {result.volume_executed}"
                )
                
                self.stats['orders_executed'] += 1
                
                # Adicionar ao portfolio
                position = {
                    'strategy_name': self.name,
                    'ticket': result.ticket,
                    'symbol': signal.symbol,
                    'direction': signal.signal_type.value,
                    'size': result.volume_executed,
                    'entry_price': result.price_executed,
                    'tp': signal.take_profit,
                    'sl': signal.stop_loss,
                    'timestamp': signal.timestamp,
                    'magic': self.magic_number,
                    'metadata': signal.metadata
                }
                
                self.portfolio_manager.add_position(position)
                
                # Publicar evento
                self.event_bus.publish(Event(
                    event_type=EventType.ORDER_EXECUTED,
                    data={
                        'strategy': self.name,
                        'ticket': result.ticket,
                        'symbol': signal.symbol,
                        'direction': signal.signal_type.value,
                        'price': result.price_executed,
                        'magic_number': self.magic_number
                    }
                ))
                
                return True
                
            else:
                self.logger.error(
                    f"✗ Ordem rejeitada | "
                    f"Status: {result.status.value} | "
                    f"Mensagem: {result.message}"
                )
                self.stats['orders_rejected'] += 1
                return False
                
        except Exception as e:
            self.logger.error(f"Exceção ao executar ordem: {e}", exc_info=True)
            self.stats['orders_rejected'] += 1
            return False
    
    def _close_positions(self) -> None:
        """Fecha todas as posições da estratégia"""
        positions = self.portfolio_manager.get_positions(self.name)
        
        if not positions:
            self.logger.debug("Nenhuma posição para fechar")
            return
        
        self.logger.info(f"Fechando {len(positions)} posições")
        
        for position in positions:
            try:
                result = self.adapter.close_position(position['ticket'])
                
                if result.status == OrderStatus.SUCCESS:
                    self.logger.info(f"✓ Posição #{position['ticket']} fechada")
                    self.stats['positions_closed'] += 1
                else:
                    self.logger.warning(
                        f"Falha ao fechar posição #{position['ticket']}: "
                        f"{result.message}"
                    )
                    
            except Exception as e:
                self.logger.error(
                    f"Exceção ao fechar posição #{position['ticket']}: {e}"
                )
    
    def _should_add_position(
        self,
        existing_positions: List[Dict],
        new_signal: TradingSignal
    ) -> bool:
        """
        Decide se deve adicionar nova posição quando já existem outras.
        
        Subclasses podem sobrescrever para lógica customizada.
        
        Args:
            existing_positions: Lista de posições abertas
            new_signal: Novo sinal a executar
            
        Returns:
            True se deve adicionar, False caso contrário
        """
        # Lógica padrão: não adicionar se já houver posição na mesma direção
        for pos in existing_positions:
            if pos['direction'] == new_signal.signal_type.value:
                return False
        
        return True
    
    # Hooks para subclasses (podem ser sobrescritos)
    
    def on_regime_changed(self, data: Dict[str, Any]) -> None:
        """Hook chamado quando regime muda (subclasses podem sobrescrever)"""
        pass
    
    def on_order_executed(self, data: Dict[str, Any]) -> None:
        """Hook chamado quando ordem é executada (subclasses podem sobrescrever)"""
        pass
    
    def on_position_closed(self, data: Dict[str, Any]) -> None:
        """Hook chamado quando posição é fechada (subclasses podem sobrescrever)"""
        pass
    
    # Controle de estado
    
    def activate(self) -> None:
        """Ativa a estratégia"""
        self.is_active = True
        self.logger.info(f"Estratégia '{self.name}' ATIVADA")
    
    def deactivate(self) -> None:
        """Desativa a estratégia (não gerará novos sinais)"""
        self.is_active = False
        self.logger.info(f"Estratégia '{self.name}' DESATIVADA")
    
    def get_statistics(self) -> Dict[str, Any]:
        """Retorna estatísticas da estratégia"""
        return {
            'name': self.name,
            'symbol': self.symbol,
            'is_active': self.is_active,
            **self.stats,
            'open_positions': len(self.portfolio_manager.get_positions(self.name))
        }