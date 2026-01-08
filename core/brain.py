"""
H3Tech V7 - Market Regime Detector (Brain)
===========================================
Motor quantitativo para detecção de regime de mercado.
Versão corrigida: Compatibilidade NumPy/Pandas.
"""

import numpy as np
import pandas as pd
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Dict, Any, Tuple, List
from enum import Enum

# --- IMPORTS DE INFRAESTRUTURA ---
try:
    from infrastructure.config_manager import ConfigManager
    from core.event_bus import EventBus, Event, EventType
except ImportError:
    # Classes Dummy apenas para evitar crash se import falhar (Fallback)
    class ConfigManager:
        def get(self, k, d=None): return d
        @classmethod
        def instance(cls): return cls()
    class EventBus:
        def publish(self, e): pass
        @classmethod
        def instance(cls): return cls()
    class EventType(Enum): MARKET_REGIME_CHANGED = "mrc"
    class Event: 
        def __init__(self, t, d): pass

class RegimeType(Enum):
    TRENDING_BULL = "TRENDING_BULL"
    TRENDING_BEAR = "TRENDING_BEAR"
    RANGING = "RANGING"
    BREAKOUT_BULL = "BREAKOUT_BULL"
    BREAKOUT_BEAR = "BREAKOUT_BEAR"
    COMPRESSION = "COMPRESSION"
    UNCERTAIN = "UNCERTAIN"

@dataclass
class RegimeMetrics:
    timestamp: datetime
    score: float
    quality: float
    volatility: float
    trend_strength: float
    regime_type: RegimeType
    indicators: Dict[str, float] = field(default_factory=dict)

class MarketRegimeDetector:
    def __init__(self, config_manager=None, event_bus=None):
        self.config = config_manager or ConfigManager.instance()
        self.event_bus = event_bus or EventBus.instance()
        self.logger = logging.getLogger("H3Tech.Brain")
        self._load_config()
        self.last_score = None
        self.last_regime = None
        self.logger.info("Brain Inicializado e Pronto.")

    def _load_config(self):
        c = self.config
        self.rsi_period = c.get('brain.rsi_period', 14)
        self.adx_period = c.get('brain.adx_period', 14)
        self.adx_trend_threshold = c.get('brain.adx_trend_threshold', 25)
        self.atr_period = c.get('brain.atr_period', 14)
        self.bb_period = c.get('brain.bb_period', 20)
        self.bb_std = c.get('brain.bb_std', 2.0)
        self.regime_change_threshold = 0.3

    def analyze(self, df: pd.DataFrame) -> RegimeMetrics:
        if df is None or df.empty or len(df) < 50:
            return RegimeMetrics(datetime.now(), 0, 0, 0, 0, RegimeType.UNCERTAIN)

        try:
            # 1. Calcular Indicadores
            indicators = self._calculate_indicators(df)
            
            # 2. Calcular Scores
            regime_score = self._calculate_regime_score(indicators)
            quality_score = self._calculate_quality_score(indicators, df)
            regime_type = self._classify_regime(regime_score, indicators)
            
            # 3. Métricas Finais
            metrics = RegimeMetrics(
                timestamp=datetime.now(),
                score=regime_score,
                quality=quality_score,
                volatility=indicators['atr_norm'], # Usando ATR normalizado
                trend_strength=indicators['adx'],
                regime_type=regime_type,
                indicators=indicators
            )

            self._check_regime_change(metrics)
            return metrics

        except Exception as e:
            self.logger.error(f"Erro Fatal no Brain: {e}", exc_info=True)
            return RegimeMetrics(datetime.now(), 0, 0, 0, 0, RegimeType.UNCERTAIN)

    def _calculate_indicators(self, df: pd.DataFrame) -> Dict[str, float]:
        # Helper para pegar último valor com segurança (Seja Series ou Array)
        def last(series):
            if isinstance(series, (pd.Series, pd.DataFrame)):
                return float(series.iloc[-1])
            return float(series[-1])

        # RSI
        rsi_series = self._calc_rsi_series(df['close'], self.rsi_period)
        
        # ATR
        atr_series = self._calc_atr_series(df, self.atr_period)
        
        # Bollinger
        u, m, l, w, p = self._calc_bb_values(df['close'], self.bb_period, self.bb_std)
        
        # ADX
        adx, dip, dim = self._calc_adx_values(df, self.adx_period)

        # Normalizar volatilidade
        atr_val = last(atr_series)
        atr_norm = np.clip((atr_val - 0.0001) / 0.002, 0.0, 1.0)

        return {
            'rsi': last(rsi_series),
            'atr': atr_val,
            'atr_norm': atr_norm,
            'bb_width': w,
            'bb_position': p,
            'adx': adx,
            'di_plus': dip,
            'di_minus': dim
        }

    # --- MATEMÁTICA VETORIZADA ---

    def _calc_rsi_series(self, series, period):
        delta = series.diff()
        gain = delta.where(delta > 0, 0.0)
        loss = -delta.where(delta < 0, 0.0)
        avg_gain = gain.rolling(period).mean()
        avg_loss = loss.rolling(period).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50.0)

    def _calc_atr_series(self, df, period):
        h, l, c = df['high'], df['low'], df['close']
        tr1 = h - l
        tr2 = (h - c.shift()).abs()
        tr3 = (l - c.shift()).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.rolling(period).mean().fillna(0.0)

    def _calc_bb_values(self, series, period, std_dev):
        mid = series.rolling(period).mean()
        std = series.rolling(period).std()
        up = mid + (std * std_dev)
        low = mid - (std * std_dev)
        
        # Pegar últimos valores
        p = series.iloc[-1]
        u = up.iloc[-1]
        l = low.iloc[-1]
        m = mid.iloc[-1]
        
        if np.isnan(u): return 0,0,0,0,0.5
        
        width = (u - l) / m if m != 0 else 0
        pos = (p - l) / (u - l) if u != l else 0.5
        return u, m, l, width, pos

    def _calc_adx_values(self, df, period):
        h, l, c = df['high'], df['low'], df['close']
        p_dm = h.diff().clip(lower=0)
        m_dm = -l.diff().clip(upper=0) # clip upper 0 pq diff negativo é queda
        m_dm = m_dm.where(m_dm > 0, 0) # Forçar positivo para cálculo

        # Ajuste direcional real
        p_dm = np.where((h.diff() > -l.diff()) & (h.diff() > 0), h.diff(), 0.0)
        m_dm = np.where((-l.diff() > h.diff()) & (-l.diff() > 0), -l.diff(), 0.0)
        
        # Converter para Series para rolling
        p_dm = pd.Series(p_dm, index=df.index)
        m_dm = pd.Series(m_dm, index=df.index)
        
        tr = self._calc_atr_series(df, 1) # TR de 1 periodo
        tr_smooth = tr.rolling(period).sum()
        
        p_di = 100 * (p_dm.rolling(period).sum() / tr_smooth)
        m_di = 100 * (m_dm.rolling(period).sum() / tr_smooth)
        
        dx = 100 * (p_di - m_di).abs() / (p_di + m_di)
        adx = dx.rolling(period).mean()
        
        return (
            float(adx.iloc[-1]) if not np.isnan(adx.iloc[-1]) else 0.0,
            float(p_di.iloc[-1]) if not np.isnan(p_di.iloc[-1]) else 0.0,
            float(m_di.iloc[-1]) if not np.isnan(m_di.iloc[-1]) else 0.0
        )

    def _calculate_regime_score(self, ind):
        # RSI Score
        rsi_s = (ind['rsi'] - 50) / 50
        
        # BB Score
        bb_s = (ind['bb_position'] - 0.5) * 2
        
        # ADX Score
        adx_s = 0.0
        if ind['adx'] > self.adx_trend_threshold:
            diff = ind['di_plus'] - ind['di_minus']
            tot = ind['di_plus'] + ind['di_minus']
            adx_s = diff / tot if tot > 0 else 0
            
        final = (0.3 * rsi_s) + (0.3 * bb_s) + (0.4 * adx_s)
        return float(np.clip(final, -1.0, 1.0))

    def _calculate_quality_score(self, ind, df):
        # Simplificado para robustez
        q_adx = np.clip(ind['adx'] / 50, 0, 1)
        
        # Candle Body
        last = df.iloc[-1]
        body = abs(last['close'] - last['open'])
        rng = last['high'] - last['low']
        q_candle = body / rng if rng > 0 else 0
        
        return (0.6 * q_adx) + (0.4 * q_candle)

    def _classify_regime(self, score, ind):
        if ind['bb_width'] < 0.015: return RegimeType.COMPRESSION
        if ind['adx'] > self.adx_trend_threshold:
            if score > 0.5: return RegimeType.TRENDING_BULL
            if score < -0.5: return RegimeType.TRENDING_BEAR
        if abs(score) < 0.3: return RegimeType.RANGING
        return RegimeType.UNCERTAIN

    def _check_regime_change(self, metrics):
        if self.last_regime != metrics.regime_type:
            try:
                self.event_bus.publish(Event(
                    EventType.MARKET_REGIME_CHANGED, 
                    {'new_regime': metrics.regime_type.value, 'score': metrics.score}
                ))
            except: pass
            self.last_regime = metrics.regime_type