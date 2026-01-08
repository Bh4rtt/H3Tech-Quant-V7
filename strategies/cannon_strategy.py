"""
H3Tech V7 - Cannon Strategy
============================
Estratégia de seguimento de tendência (Trend Following).

Perfil:
- Especializada em mercados TRENDING (Bull/Bear)
- Entra a favor do fluxo dominante
- Take profit largo (deixa a tendência correr)
- Trailing stop para proteger ganhos
- Aguarda confirmação de força (ADX > 25)

Ideologia:
"Cannon dispara quando a batalha já começou. Surfar a onda, não criá-la."

Author: H3Tech Quantitative Team
Created: 2025-01-06
"""

import logging
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Optional, List, Dict

from .base_strategy import (
    BaseStrategy,
    TradingSignal,
    SignalType,
    RegimeMetrics
)

# Imports do core
try:
    from ..core.brain import RegimeType
except ImportError:
    from enum import Enum
    class RegimeType(Enum):
        TRENDING_BULL = "TRENDING_BULL"
        TRENDING_BEAR = "TRENDING_BEAR"
        BREAKOUT_BULL = "BREAKOUT_BULL"
        BREAKOUT_BEAR = "BREAKOUT_BEAR"


# ============================================================================
# CLASSE CANNON STRATEGY
# ============================================================================

class CannonStrategy(BaseStrategy):
    """
    Estratégia Cannon: Seguimento de Tendência Agressivo.
    
    Filosofia:
    - Entra apenas em tendências confirmadas (ADX > 25)
    - Busca alvos largos (5-8 ATR)
    - Usa trailing stop para surfar a onda
    - Adiciona posições em pullbacks (pyramiding)
    
    Parâmetros Configuráveis:
    - min_adx: ADX mínimo para operar (padrão: 25)
    - min_score: Score mínimo para entrada (padrão: 0.5)
    - tp_atr_multiplier: Multiplicador de ATR para TP (padrão: 5.0)
    - sl_atr_multiplier: Multiplicador de ATR para SL inicial (padrão: 3.0)
    - trailing_atr_multiplier: ATR para trailing stop (padrão: 2.0)
    - allow_pyramiding: Permitir adicionar posições (padrão: True)
    - max_pyramid_levels: Máximo de níveis (padrão: 3)
    """
    
    def __init__(self, *args, **kwargs):
        """
        Inicializa Cannon com parâmetros específicos.
        """
        # Parâmetros específicos
        self.min_adx = kwargs.pop('min_adx', 25)
        self.min_score = kwargs.pop('min_score', 0.5)
        self.tp_atr_multiplier = kwargs.pop('tp_atr_multiplier', 5.0)
        self.sl_atr_multiplier = kwargs.pop('sl_atr_multiplier', 3.0)
        self.trailing_atr_multiplier = kwargs.pop('trailing_atr_multiplier', 2.0)
        self.allow_pyramiding = kwargs.pop('allow_pyramiding', True)
        self.max_pyramid_levels = kwargs.pop('max_pyramid_levels', 3)
        
        # Inicializar base
        super().__init__(*args, **kwargs)
        
        self.logger.info(
            f"Cannon configurado: "
            f"ADX > {self.min_adx} | Score > {self.min_score} | "
            f"TP/SL: {self.tp_atr_multiplier}/{self.sl_atr_multiplier} ATR | "
            f"Pyramiding: {self.allow_pyramiding}"
        )

    def generate_signal(
        self,
        df: pd.DataFrame,
        regime_metrics: RegimeMetrics
    ) -> Optional[TradingSignal]:
        """
        Gera sinal de trading baseado em seguimento de tendência.
        """
        self.logger.debug(
            f"Cannon analisando... | "
            f"Regime: {regime_metrics.regime_type.value} | "
            f"Score: {regime_metrics.score:.2f} | "
            f"ADX: {regime_metrics.trend_strength:.1f}"
        )
        
        # FILTRO 1: Regime deve ser TRENDING
        favorable_regimes = [
            RegimeType.TRENDING_BULL,
            RegimeType.TRENDING_BEAR,
            RegimeType.BREAKOUT_BULL,
            RegimeType.BREAKOUT_BEAR,
        ]
        
        if regime_metrics.regime_type not in favorable_regimes:
            return None
        
        # FILTRO 2: ADX deve ser forte
        if regime_metrics.trend_strength < self.min_adx:
            return None
        
        # FILTRO 3: Score deve indicar direção clara
        if abs(regime_metrics.score) < self.min_score:
            return None
        
        # Obter indicadores
        di_plus = regime_metrics.indicators.get('di_plus', 0)
        di_minus = regime_metrics.indicators.get('di_minus', 0)
        atr = regime_metrics.indicators.get('atr', 0.0001)
        bb_position = regime_metrics.indicators.get('bb_position', 0.5)
        
        # Preço atual
        current_price = df['close'].iloc[-1]
        
        # LÓGICA DE SINAL
        signal_type = None
        confidence = 0.0
        reason = ""
        
        # COMPRA: Tendência de alta confirmada
        if regime_metrics.score > self.min_score and di_plus > di_minus:
            signal_type = SignalType.BUY
            
            # Confidence baseada em força da tendência
            score_strength = min(regime_metrics.score, 1.0)
            adx_strength = min(regime_metrics.trend_strength / 50, 1.0)
            di_divergence = (di_plus - di_minus) / max(di_plus + di_minus, 1)
            
            confidence = (score_strength + adx_strength + di_divergence) / 3
            confidence = min(confidence, 1.0)
            
            reason = f"TrendFollow_Bull_ADX{regime_metrics.trend_strength:.0f}"
            
            self.logger.info(
                f"🔥 Cannon detectou TENDÊNCIA DE ALTA | "
                f"Score: {regime_metrics.score:.2f} | "
                f"ADX: {regime_metrics.trend_strength:.1f} | "
                f"Confidence: {confidence:.2f}"
            )
        
        # VENDA: Tendência de baixa confirmada
        elif regime_metrics.score < -self.min_score and di_minus > di_plus:
            signal_type = SignalType.SELL
            
            # Confidence baseada em força da tendência
            score_strength = min(abs(regime_metrics.score), 1.0)
            adx_strength = min(regime_metrics.trend_strength / 50, 1.0)
            di_divergence = (di_minus - di_plus) / max(di_plus + di_minus, 1)
            
            confidence = (score_strength + adx_strength + di_divergence) / 3
            confidence = min(confidence, 1.0)
            
            reason = f"TrendFollow_Bear_ADX{regime_metrics.trend_strength:.0f}"
            
            self.logger.info(
                f"🔥 Cannon detectou TENDÊNCIA DE BAIXA | "
                f"Score: {regime_metrics.score:.2f} | "
                f"ADX: {regime_metrics.trend_strength:.1f} | "
                f"Confidence: {confidence:.2f}"
            )
        
        else:
            return None
        
        # Calcular TP e SL largos (trend following)
        tp_distance = atr * self.tp_atr_multiplier
        sl_distance = atr * self.sl_atr_multiplier
        
        if signal_type == SignalType.BUY:
            take_profit = current_price + tp_distance
            stop_loss = current_price - sl_distance
        else:  # SELL
            take_profit = current_price - tp_distance
            stop_loss = current_price + sl_distance
        
        # Tamanho da posição (mais agressivo que Sniper)
        base_size = 0.02
        adjusted_size = base_size * confidence
        adjusted_size = max(0.01, round(adjusted_size, 2))
        
        # Criar sinal
        signal = TradingSignal(
            timestamp=datetime.now(),
            signal_type=signal_type,
            symbol=self.symbol,
            confidence=confidence,
            entry_price=current_price,
            take_profit=take_profit,
            stop_loss=stop_loss,
            size=adjusted_size,
            reason=reason,
            metadata={
                'adx': regime_metrics.trend_strength,
                'di_plus': di_plus,
                'di_minus': di_minus,
                'score': regime_metrics.score,
                'atr': atr,
                'regime': regime_metrics.regime_type.value,
                'bb_position': bb_position,
            }
        )
        
        return signal

    def _should_add_position(
        self,
        existing_positions: List[Dict],
        new_signal: TradingSignal
    ) -> bool:
        """
        Sobrescreve lógica de pyramiding.
        """
        if not self.allow_pyramiding:
            return False
        
        # Contar posições na mesma direção
        same_direction = [
            p for p in existing_positions
            if p['direction'] == new_signal.signal_type.value
        ]
        
        if len(same_direction) >= self.max_pyramid_levels:
            return False
        
        # Verificar se é um pullback favorável
        if same_direction:
            last_entry_price = same_direction[-1]['entry_price']
            current_price = new_signal.entry_price
            
            if new_signal.signal_type == SignalType.BUY:
                # Para compra, queremos preço mais baixo (pullback)
                if current_price >= last_entry_price:
                    return False
            else:  # SELL
                # Para venda, queremos preço mais alto (pullback)
                if current_price <= last_entry_price:
                    return False
        
        self.logger.info(
            f"✓ Pyramiding aprovado: Nível {len(same_direction) + 1}/{self.max_pyramid_levels}"
        )
        return True

    def on_regime_changed(self, data: dict) -> None:
        """
        Cannon fecha posições se regime virar RANGING ou COMPRESSION.
        """
        new_regime = data.get('new_regime')
        
        # Se virar ranging/compression, fechar posições
        if new_regime in ['RANGING', 'COMPRESSION', 'UNCERTAIN']:
            self.logger.warning(
                f"Regime mudou para {new_regime}. "
                f"Tendência acabou. Fechando posições."
            )
            self._close_positions()