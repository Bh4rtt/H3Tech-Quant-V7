"""
H3Tech V7 - Market Regime Detector (Brain)
===========================================
Motor quantitativo para detecção de regime de mercado usando análise técnica vetorizada.

Características:
- Análise multidimensional: RSI, ATR, Bollinger Bands, ADX
- Score contínuo (-1.0 a +1.0) para regime de mercado
- Quality score (0.0 a 1.0) para confiabilidade do sinal
- Performance otimizada com NumPy/Pandas vetorizado
- Integração com Event Bus para notificações em tempo real
- Configuração dinâmica via ConfigManager

Arquitetura:
- Zero dependências de I/O (lógica pura)
- Thread-safe para uso em produção
- Tratamento robusto de edge cases (NaN, zeros, séries curtas)

Author: H3Tech Quantitative Team
Created: 2025-01-06
"""

import numpy as np
import pandas as pd
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Dict, Any, Tuple
from enum import Enum

# Imports internos (assumindo estrutura H3Tech V7)
try:
    from ..infrastructure.config_manager import ConfigManager
    from .event_bus import EventBus, Event, EventType
except ImportError:
    # Fallback para desenvolvimento/testes isolados
    class ConfigManager:
        def get(self, key: str, default: Any = None) -> Any:
            return default
    
    class EventType(Enum):
        MARKET_REGIME_CHANGED = "market_regime_changed"
    
    class Event:
        def __init__(self, event_type: EventType, data: Dict):
            self.type = event_type
            self.data = data
    
    class EventBus:
        def publish(self, event: Event):
            pass


# ============================================================================
# ENUMS E CONSTANTES
# ============================================================================

class RegimeType(Enum):
    """Tipos de regime de mercado"""
    TRENDING_BULL = "TRENDING_BULL"        # Tendência de alta forte
    TRENDING_BEAR = "TRENDING_BEAR"        # Tendência de baixa forte
    RANGING = "RANGING"                    # Lateral (range-bound)
    BREAKOUT_BULL = "BREAKOUT_BULL"        # Rompimento para cima
    BREAKOUT_BEAR = "BREAKOUT_BEAR"        # Rompimento para baixo
    COMPRESSION = "COMPRESSION"            # Compressão (pré-explosão)
    UNCERTAIN = "UNCERTAIN"                # Sinal misto/inconclusivo


# Thresholds padrão (podem ser sobrescritos por config)
DEFAULT_CONFIG = {
    'rsi_period': 14,
    'rsi_overbought': 70,
    'rsi_oversold': 30,
    'atr_period': 14,
    'bb_period': 20,
    'bb_std': 2.0,
    'adx_period': 14,
    'adx_trend_threshold': 25,
    'regime_change_threshold': 0.3,  # Mudança mínima de score para disparar evento
}


# ============================================================================
# DATACLASSES
# ============================================================================

@dataclass
class RegimeMetrics:
    """
    Métricas completas do regime de mercado.
    
    Attributes:
        timestamp: Momento da análise
        score: Score do regime (-1.0 = Bear extremo, +1.0 = Bull extremo)
        quality: Confiabilidade do sinal (0.0 = Ruído, 1.0 = Límpido)
        volatility: Volatilidade normalizada (baseada em ATR)
        trend_strength: Força da tendência (ADX)
        regime_type: Classificação categórica do regime
        indicators: Valores brutos dos indicadores para debug/telemetria
    """
    timestamp: datetime
    score: float
    quality: float
    volatility: float
    trend_strength: float
    regime_type: RegimeType
    indicators: Dict[str, float] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Converte para dicionário (útil para logging/telemetria)"""
        return {
            'timestamp': self.timestamp.isoformat(),
            'score': round(self.score, 4),
            'quality': round(self.quality, 4),
            'volatility': round(self.volatility, 4),
            'trend_strength': round(self.trend_strength, 2),
            'regime_type': self.regime_type.value,
            'indicators': self.indicators
        }


# ============================================================================
# CLASSE PRINCIPAL: MARKET REGIME DETECTOR
# ============================================================================

class MarketRegimeDetector:
    """
    Detector de regime de mercado usando análise técnica multidimensional.
    
    Pipeline de Análise:
    1. Calcular indicadores técnicos (RSI, ATR, BB, ADX)
    2. Normalizar valores para escala [-1, 1] ou [0, 1]
    3. Combinar indicadores em score ponderado
    4. Calcular quality score baseado em coerência dos sinais
    5. Classificar regime categoricamente
    6. Publicar eventos se regime mudou significativamente
    
    Exemplo de uso:
        config = ConfigManager()
        event_bus = EventBus()
        brain = MarketRegimeDetector(config, event_bus)
        
        # Análise em tempo real
        metrics = brain.analyze(df_candles)
        
        print(f"Regime: {metrics.regime_type.value}")
        print(f"Score: {metrics.score:.2f}")
        print(f"Quality: {metrics.quality:.2f}")
    """
    
    def __init__(
        self,
        config_manager: Optional[ConfigManager] = None,
        event_bus: Optional[EventBus] = None
    ):
        """
        Inicializa o detector.
        
        Args:
            config_manager: Gerenciador de configurações (opcional)
            event_bus: Barramento de eventos (opcional)
        """
        self.config = config_manager or ConfigManager()
        self.event_bus = event_bus or EventBus()
        self.logger = logging.getLogger(__name__)
        
        # Carregar parâmetros de configuração
        self._load_config()
        
        # Estado interno
        self.last_score: Optional[float] = None
        self.last_regime: Optional[RegimeType] = None
        
        self.logger.info(
            f"MarketRegimeDetector inicializado | "
            f"RSI={self.rsi_period} | ATR={self.atr_period} | "
            f"BB={self.bb_period} | ADX={self.adx_period}"
        )
    
    def _load_config(self) -> None:
        """Carrega parâmetros de configuração"""
        self.rsi_period = self.config.get('brain.rsi_period', DEFAULT_CONFIG['rsi_period'])
        self.rsi_overbought = self.config.get('brain.rsi_overbought', DEFAULT_CONFIG['rsi_overbought'])
        self.rsi_oversold = self.config.get('brain.rsi_oversold', DEFAULT_CONFIG['rsi_oversold'])
        
        self.atr_period = self.config.get('brain.atr_period', DEFAULT_CONFIG['atr_period'])
        
        self.bb_period = self.config.get('brain.bb_period', DEFAULT_CONFIG['bb_period'])
        self.bb_std = self.config.get('brain.bb_std', DEFAULT_CONFIG['bb_std'])
        
        self.adx_period = self.config.get('brain.adx_period', DEFAULT_CONFIG['adx_period'])
        self.adx_trend_threshold = self.config.get(
            'brain.adx_trend_threshold',
            DEFAULT_CONFIG['adx_trend_threshold']
        )
        
        self.regime_change_threshold = self.config.get(
            'brain.regime_change_threshold',
            DEFAULT_CONFIG['regime_change_threshold']
        )
    
    def analyze(self, df: pd.DataFrame) -> RegimeMetrics:
        """
        Análise completa de regime de mercado.
        
        Args:
            df: DataFrame com colunas OHLCV (open, high, low, close, volume)
                Deve ter pelo menos 50+ barras para análise confiável
        
        Returns:
            RegimeMetrics com análise completa
        
        Raises:
            ValueError: Se DataFrame inválido ou insuficiente
        """
        # Validação de entrada
        self._validate_dataframe(df)
        
        # Trabalhar com cópia para não alterar original
        data = df.copy()
        
        # 1. Calcular todos os indicadores (vetorizado)
        indicators = self._calculate_indicators(data)
        
        # 2. Calcular score do regime
        regime_score = self._calculate_regime_score(indicators)
        
        # 3. Calcular quality score
        quality_score = self._calculate_quality_score(indicators, data)
        
        # 4. Classificar regime categoricamente
        regime_type = self._classify_regime(regime_score, indicators)
        
        # 5. Normalizar volatilidade
        volatility_normalized = self._normalize_volatility(indicators['atr'])
        
        # 6. Criar objeto de métricas
        metrics = RegimeMetrics(
            timestamp=datetime.now(),
            score=regime_score,
            quality=quality_score,
            volatility=volatility_normalized,
            trend_strength=indicators['adx'],
            regime_type=regime_type,
            indicators={
                'rsi': indicators['rsi'],
                'atr': indicators['atr'],
                'bb_width': indicators['bb_width'],
                'bb_position': indicators['bb_position'],
                'adx': indicators['adx'],
                'di_plus': indicators['di_plus'],
                'di_minus': indicators['di_minus'],
            }
        )
        
        # 7. Verificar se deve publicar evento de mudança de regime
        self._check_regime_change(metrics)
        
        return metrics
    
    def _validate_dataframe(self, df: pd.DataFrame) -> None:
        """Valida DataFrame de entrada"""
        if df is None or df.empty:
            raise ValueError("DataFrame vazio fornecido")
        
        required_columns = ['open', 'high', 'low', 'close', 'volume']
        missing = [col for col in required_columns if col not in df.columns]
        
        if missing:
            raise ValueError(f"Colunas faltando no DataFrame: {missing}")
        
        min_bars = max(self.rsi_period, self.atr_period, self.bb_period, self.adx_period) + 20
        
        if len(df) < min_bars:
            raise ValueError(
                f"DataFrame com {len(df)} barras é insuficiente. "
                f"Mínimo necessário: {min_bars}"
            )
    
    def _calculate_indicators(self, df: pd.DataFrame) -> Dict[str, float]:
        """
        Calcula todos os indicadores técnicos de forma vetorizada.
        
        Returns:
            Dict com valores dos indicadores (última barra)
        """
        # RSI (Relative Strength Index)
        rsi_value = self._calculate_rsi(df['close'], self.rsi_period)
        
        # ATR (Average True Range)
        atr_value = self._calculate_atr(df, self.atr_period)
        
        # Bollinger Bands
        bb_upper, bb_middle, bb_lower, bb_width, bb_position = self._calculate_bollinger_bands(
            df['close'], self.bb_period, self.bb_std
        )
        
        # ADX (Average Directional Index)
        adx_value, di_plus, di_minus = self._calculate_adx(df, self.adx_period)
        
        return {
            'rsi': rsi_value,
            'atr': atr_value,
            'bb_upper': bb_upper,
            'bb_middle': bb_middle,
            'bb_lower': bb_lower,
            'bb_width': bb_width,
            'bb_position': bb_position,
            'adx': adx_value,
            'di_plus': di_plus,
            'di_minus': di_minus,
        }
    
    def _calculate_rsi(self, series: pd.Series, period: int) -> float:
        """
        Calcula RSI (Relative Strength Index) vetorizado.
        
        Fórmula:
            RSI = 100 - (100 / (1 + RS))
            onde RS = Average Gain / Average Loss
        """
        delta = series.diff()
        
        gain = delta.where(delta > 0, 0.0)
        loss = -delta.where(delta < 0, 0.0)
        
        avg_gain = gain.rolling(window=period, min_periods=period).mean()
        avg_loss = loss.rolling(window=period, min_periods=period).mean()
        
        # Evitar divisão por zero
        rs = np.where(avg_loss != 0, avg_gain / avg_loss, 0)
        rsi = 100 - (100 / (1 + rs))
        
        # Retornar último valor válido
        rsi_value = rsi.iloc[-1]
        
        return float(rsi_value) if not np.isnan(rsi_value) else 50.0
    
    def _calculate_atr(self, df: pd.DataFrame, period: int) -> float:
        """
        Calcula ATR (Average True Range) vetorizado.
        
        True Range = max(high-low, |high-close_prev|, |low-close_prev|)
        ATR = média do True Range
        """
        high = df['high']
        low = df['low']
        close = df['close']
        
        # True Range
        tr1 = high - low
        tr2 = (high - close.shift()).abs()
        tr3 = (low - close.shift()).abs()
        
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        
        # ATR = média móvel do TR
        atr = tr.rolling(window=period, min_periods=period).mean()
        
        atr_value = atr.iloc[-1]
        
        return float(atr_value) if not np.isnan(atr_value) else 0.0
    
    def _calculate_bollinger_bands(
        self,
        series: pd.Series,
        period: int,
        std_dev: float
    ) -> Tuple[float, float, float, float, float]:
        """
        Calcula Bollinger Bands vetorizado.
        
        Returns:
            (upper, middle, lower, width, position)
            - width: largura normalizada das bandas
            - position: posição do preço nas bandas (0.0 = lower, 1.0 = upper)
        """
        # Banda do meio = SMA
        middle = series.rolling(window=period, min_periods=period).mean()
        
        # Desvio padrão
        std = series.rolling(window=period, min_periods=period).std()
        
        # Bandas superior e inferior
        upper = middle + (std * std_dev)
        lower = middle - (std * std_dev)
        
        # Largura das bandas (normalizada pela banda do meio)
        width = (upper - lower) / middle
        width = width.replace([np.inf, -np.inf], np.nan).fillna(0)
        
        # Posição do preço atual nas bandas
        # 0.0 = na banda inferior, 0.5 = no meio, 1.0 = na banda superior
        price = series.iloc[-1]
        upper_val = upper.iloc[-1]
        lower_val = lower.iloc[-1]
        
        if upper_val != lower_val:
            position = (price - lower_val) / (upper_val - lower_val)
            position = np.clip(position, 0.0, 1.0)
        else:
            position = 0.5
        
        return (
            float(upper.iloc[-1]) if not np.isnan(upper.iloc[-1]) else price,
            float(middle.iloc[-1]) if not np.isnan(middle.iloc[-1]) else price,
            float(lower.iloc[-1]) if not np.isnan(lower.iloc[-1]) else price,
            float(width.iloc[-1]) if not np.isnan(width.iloc[-1]) else 0.0,
            float(position)
        )
    
    def _calculate_adx(
        self,
        df: pd.DataFrame,
        period: int
    ) -> Tuple[float, float, float]:
        """
        Calcula ADX (Average Directional Index) vetorizado.
        
        ADX mede a força da tendência (não a direção).
        Valores: 0-25 (fraco), 25-50 (forte), 50+ (muito forte)
        
        Returns:
            (adx, di_plus, di_minus)
        """
        high = df['high']
        low = df['low']
        close = df['close']
        
        # +DM e -DM (Directional Movement)
        plus_dm = high.diff()
        minus_dm = -low.diff()
        
        # Zerar valores negativos
        plus_dm = plus_dm.where(plus_dm > 0, 0)
        minus_dm = minus_dm.where(minus_dm > 0, 0)
        
        # Quando +DM > -DM, -DM = 0 e vice-versa
        plus_dm = plus_dm.where(plus_dm > minus_dm, 0)
        minus_dm = minus_dm.where(minus_dm > plus_dm, 0)
        
        # ATR (já calculamos, mas recalculamos aqui para independência)
        tr1 = high - low
        tr2 = (high - close.shift()).abs()
        tr3 = (low - close.shift()).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        
        # Smooth (Wilder's smoothing)
        atr = tr.ewm(alpha=1/period, adjust=False).mean()
        plus_di = 100 * (plus_dm.ewm(alpha=1/period, adjust=False).mean() / atr)
        minus_di = 100 * (minus_dm.ewm(alpha=1/period, adjust=False).mean() / atr)
        
        # DX (Directional Index)
        dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
        dx = dx.replace([np.inf, -np.inf], np.nan).fillna(0)
        
        # ADX = média do DX
        adx = dx.ewm(alpha=1/period, adjust=False).mean()
        
        adx_value = adx.iloc[-1]
        di_plus_value = plus_di.iloc[-1]
        di_minus_value = minus_di.iloc[-1]
        
        return (
            float(adx_value) if not np.isnan(adx_value) else 0.0,
            float(di_plus_value) if not np.isnan(di_plus_value) else 0.0,
            float(di_minus_value) if not np.isnan(di_minus_value) else 0.0,
        )
    
    def _calculate_regime_score(self, indicators: Dict[str, float]) -> float:
        """
        Calcula score do regime combinando múltiplos indicadores.
        
        Score: -1.0 (Bear extremo) a +1.0 (Bull extremo)
        
        Componentes:
        1. RSI: Momentum (-1 a +1)
        2. BB Position: Posição nas bandas (-1 a +1)
        3. ADX + DI: Direção e força da tendência (-1 a +1)
        
        Pesos ajustáveis via configuração futura.
        """
        # 1. RSI Score (-1 a +1)
        # RSI < 30 = -1, RSI = 50 = 0, RSI > 70 = +1
        rsi = indicators['rsi']
        if rsi < 50:
            rsi_score = (rsi - 50) / 50  # [-1, 0]
        else:
            rsi_score = (rsi - 50) / 50  # [0, +1]
        
        rsi_score = np.clip(rsi_score, -1.0, 1.0)
        
        # 2. Bollinger Bands Position Score (-1 a +1)
        # 0.0 = lower band (-1), 0.5 = middle (0), 1.0 = upper band (+1)
        bb_position = indicators['bb_position']
        bb_score = (bb_position - 0.5) * 2  # Normalizar para [-1, +1]
        bb_score = np.clip(bb_score, -1.0, 1.0)
        
        # 3. ADX + DI Score (-1 a +1)
        # Se ADX > threshold e DI+ > DI- = Bull, DI- > DI+ = Bear
        adx = indicators['adx']
        di_plus = indicators['di_plus']
        di_minus = indicators['di_minus']
        
        if adx > self.adx_trend_threshold:
            if di_plus > di_minus:
                # Tendência de alta
                adx_score = (di_plus - di_minus) / max(di_plus + di_minus, 1)
            else:
                # Tendência de baixa
                adx_score = -(di_minus - di_plus) / max(di_plus + di_minus, 1)
        else:
            # ADX fraco = sem tendência clara
            adx_score = 0.0
        
        adx_score = np.clip(adx_score, -1.0, 1.0)
        
        # 4. Combinar scores com pesos
        # Pesos: RSI (30%), BB (30%), ADX (40%)
        w_rsi = 0.3
        w_bb = 0.3
        w_adx = 0.4
        
        final_score = (w_rsi * rsi_score) + (w_bb * bb_score) + (w_adx * adx_score)
        
        return float(np.clip(final_score, -1.0, 1.0))
    
    def _calculate_quality_score(
        self,
        indicators: Dict[str, float],
        df: pd.DataFrame
    ) -> float:
        """
        Calcula quality score (0.0 a 1.0) baseado na confiabilidade do sinal.
        
        Fatores que aumentam qualidade:
        - ADX alto (tendência forte)
        - Bollinger Bands largura adequada (não muito comprimido nem muito expandido)
        - Candles limpos (corpo > pavios)
        - Consistência entre indicadores
        
        Fatores que reduzem qualidade:
        - Bollinger Bands muito comprimido (< 0.01)
        - Bollinger Bands muito expandido (> 0.10)
        - Candles com pavios muito longos (indecisão)
        - Contradição entre indicadores
        """
        quality_components = []
        
        # 1. ADX Quality (0 a 1)
        # ADX > 40 = alta qualidade, ADX < 15 = baixa qualidade
        adx = indicators['adx']
        adx_quality = np.clip(adx / 50, 0.0, 1.0)
        quality_components.append(adx_quality)
        
        # 2. Bollinger Bands Width Quality (0 a 1)
        # Largura ideal: 0.02 a 0.08
        bb_width = indicators['bb_width']
        if 0.02 <= bb_width <= 0.08:
            bb_quality = 1.0
        elif bb_width < 0.02:
            # Muito comprimido
            bb_quality = bb_width / 0.02
        else:
            # Muito expandido
            bb_quality = max(0.0, 1.0 - (bb_width - 0.08) / 0.10)
        
        quality_components.append(bb_quality)
        
        # 3. Candle Quality (última barra)
        # Corpo grande vs pavios pequenos = alta qualidade
        last_bar = df.iloc[-1]
        body = abs(last_bar['close'] - last_bar['open'])
        upper_wick = last_bar['high'] - max(last_bar['open'], last_bar['close'])
        lower_wick = min(last_bar['open'], last_bar['close']) - last_bar['low']
        
        total_range = last_bar['high'] - last_bar['low']
        
        if total_range > 0:
            body_ratio = body / total_range
            candle_quality = body_ratio
        else:
            candle_quality = 0.0
        
        quality_components.append(candle_quality)
        
        # 4. Consistência entre indicadores (0 a 1)
        # Verificar se RSI, BB Position e ADX apontam mesma direção
        rsi = indicators['rsi']
        bb_position = indicators['bb_position']
        di_plus = indicators['di_plus']
        di_minus = indicators['di_minus']
        
        # Sinais individuais: -1 (bear), 0 (neutro), +1 (bull)
        rsi_signal = 1 if rsi > 60 else (-1 if rsi < 40 else 0)
        bb_signal = 1 if bb_position > 0.7 else (-1 if bb_position < 0.3 else 0)
        adx_signal = 1 if di_plus > di_minus else (-1 if di_minus > di_plus else 0)
        
        # Contar concordâncias
        signals = [rsi_signal, bb_signal, adx_signal]
        signals_nonzero = [s for s in signals if s != 0]
        
        if len(signals_nonzero) >= 2:
            # Verificar se concordam
            if len(set(signals_nonzero)) == 1:
                consistency = 1.0  # Todos concordam
            else:
                consistency = 0.5  # Divergência
        else:
            consistency = 0.3  # Sinais neutros
        
        quality_components.append(consistency)
        
        # Média ponderada dos componentes
        # ADX (40%), BB Width (20%), Candle (20%), Consistência (20%)
        final_quality = (
            0.4 * quality_components[0] +
            0.2 * quality_components[1] +
            0.2 * quality_components[2] +
            0.2 * quality_components[3]
        )
        
        return float(np.clip(final_quality, 0.0, 1.0))
    
    def _normalize_volatility(self, atr: float) -> float:
        """
        Normaliza ATR para escala 0.0 a 1.0.
        
        Assume que ATR típico está entre 0.0001 e 0.01 para Forex.
        Ajustar conforme o ativo.
        """
        # Para EURUSD, ATR típico em M5 está entre 0.0001 e 0.002
        atr_min = 0.0001
        atr_max = 0.002
        
        normalized = (atr - atr_min) / (atr_max - atr_min)
        
        return float(np.clip(normalized, 0.0, 1.0))
    
    def _classify_regime(self, score: float, indicators: Dict[str, float]) -> RegimeType:
        """
        Classifica regime categoricamente baseado no score e indicadores.
        
        Lógica:
        - TRENDING_BULL/BEAR: Score extremo + ADX alto
        - BREAKOUT_BULL/BEAR: Saindo de compressão + direção clara
        - COMPRESSION: BB Width muito baixo
        - RANGING: Score neutro + ADX baixo
        - UNCERTAIN: Sinais mistos
        """
        adx = indicators['adx']
        bb_width = indicators['bb_width']
        
        # Compressão (pré-explosão)
        if bb_width < 0.015:
            return RegimeType.COMPRESSION
        
        # Tendência forte
        if adx > self.adx_trend_threshold:
            if score > 0.5:
                return RegimeType.TRENDING_BULL
            elif score < -0.5:
                return RegimeType.TRENDING_BEAR
            elif score > 0.2:
                return RegimeType.BREAKOUT_BULL
            elif score < -0.2:
                return RegimeType.BREAKOUT_BEAR
        
        # Ranging (lateral)
        if abs(score) < 0.3 and adx < 20:
            return RegimeType.RANGING
        
        # Inconclusivo
        return RegimeType.UNCERTAIN
    
    def _check_regime_change(self, metrics: RegimeMetrics) -> None:
        """
        Verifica se houve mudança significativa de regime e publica evento.
        """
        if self.last_score is None:
            self.last_score = metrics.score
            self.last_regime = metrics.regime_type
            return
        
        # Verificar mudança de score
        score_change = abs(metrics.score - self.last_score)
        
        # Verificar mudança de regime categórico
        regime_changed = (metrics.regime_type != self.last_regime)
        
        if score_change >= self.regime_change_threshold or regime_changed:
            self.logger.info(
                f"Mudança de regime detectada: "
                f"{self.last_regime.value if self.last_regime else 'N/A'} → {metrics.regime_type.value} | "
                f"Score: {self.last_score:.2f} → {metrics.score:.2f}"
            )
            
            # Publicar evento
            event = Event(
                event_type=EventType.MARKET_REGIME_CHANGED,
                data={
                    'timestamp': metrics.timestamp.isoformat(),
                    'previous_score': self.last_score,
                    'new_score': metrics.score,
                    'previous_regime': self.last_regime.value if self.last_regime else None,
                    'new_regime': metrics.regime_type.value,
                    'quality': metrics.quality,
                    'trend_strength': metrics.trend_strength,
                }
            )
            
            self.event_bus.publish(event)
            
            # Atualizar estado
            self.last_score = metrics.score
            self.last_regime = metrics.regime_type


# ============================================================================
# FUNÇÕES AUXILIARES
# ============================================================================

def create_brain(Continuar21:57config_path: Optional[str] = None,
enable_events: bool = True
) -> MarketRegimeDetector:
"""
Factory para criar instância do brain com configuração.
Args:
    config_path: Caminho para arquivo de configuração (opcional)
    enable_events: Se True, conecta ao event bus

Returns:
    MarketRegimeDetector configurado
"""
config = ConfigManager(config_path) if config_path else ConfigManager()
event_bus = EventBus() if enable_events else None

return MarketRegimeDetector(config, event_bus)
============================================================================
TESTES E EXEMPLO DE USO
============================================================================
if name == "main":
# Configurar logging
logging.basicConfig(
level=logging.INFO,
format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
print("=== Teste do Market Regime Detector ===\n")

# Criar dados sintéticos para teste
np.random.seed(42)
dates = pd.date_range(start='2025-01-01', periods=200, freq='5min')

# Simular candles (tendência de alta com ruído)
close_prices = 1.08 + np.cumsum(np.random.randn(200) * 0.0001) + np.linspace(0, 0.005, 200)

df_test = pd.DataFrame({
    'open': close_prices + np.random.randn(200) * 0.0001,
    'high': close_prices + np.abs(np.random.randn(200) * 0.0002),
    'low': close_prices - np.abs(np.random.randn(200) * 0.0002),
    'close': close_prices,
    'volume': np.random.randint(100, 1000, 200)
}, index=dates)

# Criar brain
brain = MarketRegimeDetector()

# Analisar
try:
    metrics = brain.analyze(df_test)
    
    print("Resultado da Análise:")
    print("=" * 50)
    print(f"Regime: {metrics.regime_type.value}")
    print(f"Score: {metrics.score:.4f}")
    print(f"Quality: {metrics.quality:.4f}")
    print(f"Volatility: {metrics.volatility:.4f}")
    print(f"Trend Strength (ADX): {metrics.trend_strength:.2f}")
    print("\nIndicadores:")
    for key, value in metrics.indicators.items():
        print(f"  {key}: {value:.4f}")
    
    print("\n" + "=" * 50)
    print("✓ Teste concluído com sucesso")
    
except Exception as e:
    print(f"\n✗ Erro no teste: {e}")
    import traceback
    traceback.print_exc()