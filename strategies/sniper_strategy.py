"""
H3Tech V7 - Sniper Strategy
============================
Estratégia de reversão à média / scalper de alta precisão.

Perfil:
- Especializada em mercados RANGING e COMPRESSION
- Busca entradas em extremos (sobrecompra/sobrevenda)
- Take profit curto (2-3 ATR)
- Stop loss técnico e apertado
- Filtros rigorosos de qualidade

Ideologia:
"Sniper não atira sempre. Atira uma vez, certeiro."

Author: H3Tech Quantitative Team
Created: 2025-01-06
"""

import logging
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Optional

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
        RANGING = "RANGING"
        COMPRESSION = "COMPRESSION"
        TRENDING_BULL = "TRENDING_BULL"
        TRENDING_BEAR = "TRENDING_BEAR"


# ============================================================================
# CLASSE SNIPER STRATEGY
# ============================================================================

class SniperStrategy(BaseStrategy):
    """
    Estratégia Sniper: Reversão à Média de Alta Precisão.
    
    Filosofia:
    - Opera apenas em condições ideais (quality > 0.6)
    - Prefere mercados laterais ou comprimidos
    - Busca pequenos alvos com alta taxa de acerto
    - Sai rápido em caso de erro
    
    Parâmetros Configuráveis:
    - rsi_oversold: Threshold de sobrevenda (padrão: 30)
    - rsi_overbought: Threshold de sobrecompra (padrão: 70)
    - min_quality: Qualidade mínima para operar (padrão: 0.6)
    - tp_atr_multiplier: Multiplicador de ATR para TP (padrão: 2.0)
    - sl_atr_multiplier: Multiplicador de ATR para SL (padrão: 1.5)
    - max_score_threshold: Score máximo aceito (padrão: 0.4)
    """
    
    def __init__(self, *args, **kwargs):
        """
        Inicializa Sniper com parâmetros específicos.
        
        Args:
            Mesmos de BaseStrategy, mais:
            rsi_oversold (int): Threshold RSI de venda
            rsi_overbought (int): Threshold RSI de compra
            min_quality (float): Qualidade mínima
            tp_atr_multiplier (float): TP em ATRs
            sl_atr_multiplier (float): SL em ATRs
            max_score_threshold (float): Score máximo para operar
        """
        # Parâmetros específicos
        self.rsi_oversold = kwargs.pop('rsi_oversold', 30)
        self.rsi_overbought = kwargs.pop('rsi_overbought', 70)
        self.min_quality = kwargs.pop('min_quality', 0.6)
        self.tp_atr_multiplier = kwargs.pop('tp_atr_multiplier', 2.0)
        self.sl_atr_multiplier = kwargs.pop('sl_atr_multiplier', 1.5)
        self.max_score_threshold = kwargs.pop('max_score_threshold', 0.4)
        
        # Inicializar base
        super().__init__(*args, **kwargs)
        
        self.logger.info(
            f"Sniper configurado: "
            f"RSI ({self.rsi_oversold}/{self.rsi_overbought}) | "
            f"Quality > {self.min_quality} | "
            f"TP/SL: {self.tp_atr_multiplier}/{self.sl_atr_multiplier} ATR"
        )
    
    def generate_signal(
        self,
        df: pd.DataFrame,
        regime_metrics: RegimeMetrics
    ) -> Optional[TradingSignal]:
        """
        Gera sinal de trading baseado em reversão à média.
        
        Lógica:
        1. Verificar regime (deve ser RANGING ou COMPRESSION)
        2. Verificar qualidade (> min_quality)
        3. Verificar score (não estar em extremo)
        4. Buscar RSI extremo
        5. Confirmar com posição nas Bollinger Bands
        
        Args:
            df: DataFrame com histórico OHLCV
            regime_metrics: Métricas do regime atual
            
        Returns:
            TradingSignal ou None
        """
        self.logger.debug(
            f"Sniper analisando... | "
            f"Regime: {regime_metrics.regime_type.value} | "
            f"Score: {regime_metrics.score:.2f} | "
            f"Quality: {regime_metrics.quality:.2f}"
        )
        
        # FILTRO 1: Regime deve ser favorável
        favorable_regimes = [
            RegimeType.RANGING,
            RegimeType.COMPRESSION,
        ]
        
        # Aceitar também correções em trending (score não muito extremo)
        if regime_metrics.regime_type not in favorable_regimes:
            if abs(regime_metrics.score) > self.max_score_threshold:
                self.logger.debug(
                    f"Regime desfavorável: {regime_metrics.regime_type.value} "
                    f"com score extremo ({regime_metrics.score:.2f})"
                )
                return None
        
        # FILTRO 2: Qualidade mínima
        if regime_metrics.quality < self.min_quality:
            self.logger.debug(
                f"Qualidade insuficiente: {regime_metrics.quality:.2f} "
                f"< {self.min_quality}"
            )
            return None
        
        # FILTRO 3: Score não pode estar muito extremo
        if abs(regime_metrics.score) > 0.6:
            self.logger.debug(
                f"Score muito extremo: {regime_metrics.score:.2f}"
            )
            return None
        
        # Obter indicadores
        rsi = regime_metrics.indicators.get('rsi', 50)
        bb_position = regime_metrics.indicators.get('bb_position', 0.5)
        atr = regime_metrics.indicators.get('atr', 0.0001)
        
        # Preço atual
        current_price = df['close'].iloc[-1]
        
        # LÓGICA DE SINAL
        signal_type = None
        confidence = 0.0
        reason = ""
        
        # COMPRA: RSI oversold + próximo da banda inferior
        if rsi < self.rsi_oversold and bb_position < 0.3:
            signal_type = SignalType.BUY
            
            # Confidence baseada em quão extremo está
            rsi_extreme = (self.rsi_oversold - rsi) / self.rsi_oversold
            bb_extreme = (0.3 - bb_position) / 0.3
            confidence = (rsi_extreme + bb_extreme) / 2
            confidence = min(confidence, 1.0)
            
            reason = f"Reversão_Compra_RSI{rsi:.0f}_BB{bb_position:.2f}"
            
            self.logger.info(
                f"🎯 Sniper detectou oportunidade de COMPRA | "
                f"RSI: {rsi:.1f} | BB Pos: {bb_position:.2f} | "
                f"Confidence: {confidence:.2f}"
            )
        
        # VENDA: RSI overbought + próximo da banda superior
        elif rsi > self.rsi_overbought and bb_position > 0.7:
            signal_type = SignalType.SELL
            
            # Confidence baseada em quão extremo está
            rsi_extreme = (rsi - self.rsi_overbought) / (100 - self.rsi_overbought)
            bb_extreme = (bb_position - 0.7) / 0.3
            confidence = (rsi_extreme + bb_extreme) / 2
            confidence = min(confidence, 1.0)
            
            reason = f"Reversão_Venda_RSI{rsi:.0f}_BB{bb_position:.2f}"
            
            self.logger.info(
                f"🎯 Sniper detectou oportunidade de VENDA | "
                f"RSI: {rsi:.1f} | BB Pos: {bb_position:.2f} | "
                f"Confidence: {confidence:.2f}"
            )
        
        else:
            self.logger.debug(
                f"Sem sinal | RSI: {rsi:.1f} | BB: {bb_position:.2f}"
            )
            return None
        
        # Calcular TP e SL baseado em ATR
        tp_distance = atr * self.tp_atr_multiplier
        sl_distance = atr * self.sl_atr_multiplier
        
        if signal_type == SignalType.BUY:
            take_profit = current_price + tp_distance
            stop_loss = current_price - sl_distance
        else:  # SELL
            take_profit = current_price - tp_distance
            stop_loss = current_price + sl_distance
        
        # Tamanho da posição (ajustar baseado em confidence)
        base_size = 0.01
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
                'rsi': rsi,
                'bb_position': bb_position,
                'atr': atr,
                'regime': regime_metrics.regime_type.value,
                'quality': regime_metrics.quality,
                'score': regime_metrics.score,
            }
        )
        
        return signal
    
    def on_regime_changed(self, data: dict) -> None:
        """
        Callback quando regime muda.
        
        Sniper fecha posições se regime virar TRENDING forte.
        """
        new_regime = data.get('new_regime')
        new_score = data.get('new_score', 0)
        
        # Se virou trending forte, fechar posições
        if 'TRENDING' in new_regime and abs(new_score) > 0.6:
            self.logger.warning(
                f"Regime mudou para {new_regime} (score {new_score:.2f}). "
                f"Fechando posições preventivamente."
            )
            self._close_positions()