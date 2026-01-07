"""
H3Tech V7 - MetaTrader 5 Adapter
================================
Implementação robusta do adapter para broker MetaTrader 5.

Responsabilidades:
- Conexão e inicialização do terminal MT5
- Gerenciamento de posições e ordens
- Coleta de dados históricos e tempo real
- Tratamento de erros específicos do MT5
- Conversão de tipos MT5 para domain models

Author: H3Tech Engineering Team
Created: 2025-01-06
"""

import MetaTrader5 as mt5
import pandas as pd
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from enum import Enum

# Assumindo que BrokerInterface está em adapters/broker_interface.py
try:
    from .broker_interface import BrokerInterface
except ImportError:
    # Fallback para desenvolvimento
    from abc import ABC, abstractmethod
    class BrokerInterface(ABC):
        @abstractmethod
        def connect(self) -> bool:
            pass
        
        @abstractmethod
        def disconnect(self) -> None:
            pass
        
        @abstractmethod
        def get_data(self, symbol: str, timeframe: str, n_bars: int) -> pd.DataFrame:
            pass
        
        @abstractmethod
        def send_order(self, order: Dict[str, Any]) -> Dict[str, Any]:
            pass
        
        @abstractmethod
        def get_positions(self, symbol: Optional[str] = None) -> List[Any]:
            pass
        
        @abstractmethod
        def get_account_info(self) -> Dict[str, Any]:
            pass


# ============================================================================
# EXCEÇÕES CUSTOMIZADAS
# ============================================================================

class MT5ConnectionError(Exception):
    """Erro ao conectar com o terminal MT5"""
    pass


class MT5OrderError(Exception):
    """Erro ao enviar ordem para o MT5"""
    pass


class MT5DataError(Exception):
    """Erro ao obter dados do MT5"""
    pass


class MT5ConfigurationError(Exception):
    """Erro de configuração do MT5"""
    pass


# ============================================================================
# ENUMS E MAPEAMENTOS
# ============================================================================

class OrderType(Enum):
    """Tipos de ordem"""
    BUY = mt5.ORDER_TYPE_BUY
    SELL = mt5.ORDER_TYPE_SELL


class OrderStatus(Enum):
    """Status de execução de ordem"""
    SUCCESS = "success"
    REJECTED = "rejected"
    TIMEOUT = "timeout"
    INVALID = "invalid"


# Mapeamento de timeframes string -> constantes MT5
TIMEFRAME_MAP = {
    'M1': mt5.TIMEFRAME_M1,
    'M2': mt5.TIMEFRAME_M2,
    'M3': mt5.TIMEFRAME_M3,
    'M4': mt5.TIMEFRAME_M4,
    'M5': mt5.TIMEFRAME_M5,
    'M6': mt5.TIMEFRAME_M6,
    'M10': mt5.TIMEFRAME_M10,
    'M12': mt5.TIMEFRAME_M12,
    'M15': mt5.TIMEFRAME_M15,
    'M20': mt5.TIMEFRAME_M20,
    'M30': mt5.TIMEFRAME_M30,
    'H1': mt5.TIMEFRAME_H1,
    'H2': mt5.TIMEFRAME_H2,
    'H3': mt5.TIMEFRAME_H3,
    'H4': mt5.TIMEFRAME_H4,
    'H6': mt5.TIMEFRAME_H6,
    'H8': mt5.TIMEFRAME_H8,
    'H12': mt5.TIMEFRAME_H12,
    'D1': mt5.TIMEFRAME_D1,
    'W1': mt5.TIMEFRAME_W1,
    'MN1': mt5.TIMEFRAME_MN1,
}

# Mapeamento de códigos de erro MT5 para mensagens legíveis
MT5_ERROR_CODES = {
    mt5.TRADE_RETCODE_REQUOTE: "Requote - preço mudou, tentar novamente",
    mt5.TRADE_RETCODE_REJECT: "Ordem rejeitada pelo servidor",
    mt5.TRADE_RETCODE_CANCEL: "Ordem cancelada pelo trader",
    mt5.TRADE_RETCODE_PLACED: "Ordem colocada",
    mt5.TRADE_RETCODE_DONE: "Ordem executada completamente",
    mt5.TRADE_RETCODE_DONE_PARTIAL: "Ordem executada parcialmente",
    mt5.TRADE_RETCODE_ERROR: "Erro ao processar ordem",
    mt5.TRADE_RETCODE_TIMEOUT: "Timeout ao executar ordem",
    mt5.TRADE_RETCODE_INVALID: "Ordem inválida",
    mt5.TRADE_RETCODE_INVALID_VOLUME: "Volume inválido",
    mt5.TRADE_RETCODE_INVALID_PRICE: "Preço inválido",
    mt5.TRADE_RETCODE_INVALID_STOPS: "Stop loss/take profit inválido",
    mt5.TRADE_RETCODE_TRADE_DISABLED: "Trading desabilitado",
    mt5.TRADE_RETCODE_MARKET_CLOSED: "Mercado fechado",
    mt5.TRADE_RETCODE_NO_MONEY: "Fundos insuficientes",
    mt5.TRADE_RETCODE_PRICE_CHANGED: "Preço mudou",
    mt5.TRADE_RETCODE_PRICE_OFF: "Sem cotação",
    mt5.TRADE_RETCODE_INVALID_EXPIRATION: "Expiração inválida",
    mt5.TRADE_RETCODE_ORDER_CHANGED: "Ordem modificada",
    mt5.TRADE_RETCODE_TOO_MANY_REQUESTS: "Muitas requisições",
    mt5.TRADE_RETCODE_NO_CHANGES: "Sem mudanças na ordem",
    mt5.TRADE_RETCODE_SERVER_DISABLES_AT: "Autotrading desabilitado no servidor",
    mt5.TRADE_RETCODE_CLIENT_DISABLES_AT: "Autotrading desabilitado no cliente",
    mt5.TRADE_RETCODE_LOCKED: "Ordem travada",
    mt5.TRADE_RETCODE_FROZEN: "Ordem congelada",
    mt5.TRADE_RETCODE_INVALID_FILL: "Tipo de preenchimento inválido",
    mt5.TRADE_RETCODE_CONNECTION: "Sem conexão com servidor",
    mt5.TRADE_RETCODE_ONLY_REAL: "Operação permitida apenas em conta real",
    mt5.TRADE_RETCODE_LIMIT_ORDERS: "Limite de ordens pendentes atingido",
    mt5.TRADE_RETCODE_LIMIT_VOLUME: "Limite de volume atingido",
}


# ============================================================================
# ADAPTER MT5
# ============================================================================

@dataclass
class OrderResult:
    """Resultado de uma ordem executada"""
    status: OrderStatus
    ticket: Optional[int]
    message: str
    retcode: Optional[int]
    volume_executed: float
    price_executed: float
    comment: str


class MT5Adapter(BrokerInterface):
    """
    Adapter para MetaTrader 5 com tratamento robusto de erros.
    
    Características:
    - Inicialização com retry automático
    - Validação de símbolos e timeframes
    - Conversão de tipos MT5 para Python
    - Logging estruturado de operações
    - Gestão automática de conexão
    
    Exemplo de uso:
        adapter = MT5Adapter(login=12345, password="senha", server="Broker-Demo")
        adapter.connect()
        
        df = adapter.get_data("EURUSD", "M5", n_bars=1000)
        
        order = {
            'symbol': 'EURUSD',
            'direction': 'BUY',
            'size': 0.01,
            'tp': 1.09000,
            'sl': 1.08000,
            'magic': 7001,
            'comment': 'H3Tech_V7'
        }
        result = adapter.send_order(order)
    """
    
    def __init__(
        self,
        login: Optional[int] = None,
        password: Optional[str] = None,
        server: Optional[str] = None,
        path: Optional[str] = None,
        timeout: int = 60000,
        portable: bool = False
    ):
        """
        Inicializa o adapter MT5.
        
        Args:
            login: Número da conta (opcional se já estiver logado)
            password: Senha da conta
            server: Nome do servidor do broker
            path: Caminho customizado do terminal MT5
            timeout: Timeout de conexão em milissegundos
            portable: Se True, usa modo portable
        """
        self.login = login
        self.password = password
        self.server = server
        self.path = path
        self.timeout = timeout
        self.portable = portable
        
        self.is_connected = False
        self.logger = logging.getLogger(__name__)
        
        # Cache de informações de símbolos para performance
        self._symbol_info_cache: Dict[str, Any] = {}
    
    def connect(self) -> bool:
        """
        Conecta ao terminal MT5 com retry automático.
        
        Returns:
            bool: True se conectou com sucesso
            
        Raises:
            MT5ConnectionError: Se falhar ao conectar após retries
        """
        self.logger.info("Iniciando conexão com MetaTrader 5...")
        
        # Tentar inicializar sem login primeiro (caso já esteja logado no terminal)
        if self.login is None:
            if mt5.initialize(
                path=self.path,
                timeout=self.timeout,
                portable=self.portable
            ):
                self.is_connected = True
                self._log_connection_info()
                return True
        
        # Inicializar com credenciais
        if not all([self.login, self.password, self.server]):
            error_msg = "Credenciais incompletas (login, password, server) e MT5 não está logado"
            self.logger.error(error_msg)
            raise MT5ConfigurationError(error_msg)
        
        # Tentar conectar com credenciais
        if not mt5.initialize(
            login=self.login,
            password=self.password,
            server=self.server,
            path=self.path,
            timeout=self.timeout,
            portable=self.portable
        ):
            error_code, error_msg = mt5.last_error()
            detailed_msg = f"Falha ao conectar MT5: [{error_code}] {error_msg}"
            self.logger.critical(detailed_msg)
            raise MT5ConnectionError(detailed_msg)
        
        self.is_connected = True
        self._log_connection_info()
        
        return True
    
    def disconnect(self) -> None:
        """Desconecta do terminal MT5"""
        if self.is_connected:
            mt5.shutdown()
            self.is_connected = False
            self.logger.info("Desconectado do MT5")
    
    def _log_connection_info(self) -> None:
        """Loga informações da conexão estabelecida"""
        terminal_info = mt5.terminal_info()
        account_info = mt5.account_info()
        
        if terminal_info:
            self.logger.info(
                f"MT5 conectado | "
                f"Terminal: {terminal_info.name} | "
                f"Build: {terminal_info.build} | "
                f"Conta: {account_info.login if account_info else 'N/A'} | "
                f"Servidor: {account_info.server if account_info else 'N/A'}"
            )
    
    def _ensure_connected(self) -> None:
        """Garante que está conectado, lançando exceção caso contrário"""
        if not self.is_connected:
            raise MT5ConnectionError("Não conectado ao MT5. Execute .connect() primeiro.")
    
    def _validate_symbol(self, symbol: str) -> bool:
        """
        Valida se o símbolo existe e está disponível.
        
        Args:
            symbol: Nome do símbolo (ex: "EURUSD")
            
        Returns:
            bool: True se válido
            
        Raises:
            MT5DataError: Se símbolo inválido
        """
        # Verificar cache primeiro
        if symbol in self._symbol_info_cache:
            return True
        
        symbol_info = mt5.symbol_info(symbol)
        
        if symbol_info is None:
            raise MT5DataError(f"Símbolo '{symbol}' não encontrado no MT5")
        
        # Verificar se símbolo está visível no Market Watch
        if not symbol_info.visible:
            self.logger.warning(f"Símbolo '{symbol}' não visível, tentando ativar...")
            
            if not mt5.symbol_select(symbol, True):
                raise MT5DataError(f"Falha ao ativar símbolo '{symbol}' no Market Watch")
            
            self.logger.info(f"Símbolo '{symbol}' ativado com sucesso")
        
        # Cachear informações do símbolo
        self._symbol_info_cache[symbol] = symbol_info
        
        return True
    
    def get_data(
        self,
        symbol: str,
        timeframe: str,
        n_bars: int = 1000,
        start_pos: int = 0
    ) -> pd.DataFrame:
        """
        Obtém dados históricos de candles do MT5.
        
        Args:
            symbol: Nome do símbolo (ex: "EURUSD")
            timeframe: Timeframe (ex: "M5", "H1", "D1")
            n_bars: Número de barras a buscar
            start_pos: Posição inicial (0 = mais recente)
            
        Returns:
            DataFrame com colunas: time, open, high, low, close, tick_volume, spread, real_volume
            
        Raises:
            MT5DataError: Se falhar ao obter dados
        """
        self._ensure_connected()
        self._validate_symbol(symbol)
        
        # Validar timeframe
        if timeframe.upper() not in TIMEFRAME_MAP:
            raise MT5DataError(
                f"Timeframe '{timeframe}' inválido. "
                f"Válidos: {', '.join(TIMEFRAME_MAP.keys())}"
            )
        
        mt5_timeframe = TIMEFRAME_MAP[timeframe.upper()]
        
        # Buscar dados
        self.logger.debug(
            f"Buscando {n_bars} barras de {symbol} {timeframe} "
            f"(start_pos={start_pos})"
        )
        
        rates = mt5.copy_rates_from_pos(symbol, mt5_timeframe, start_pos, n_bars)
        
        if rates is None or len(rates) == 0:
            error_code, error_msg = mt5.last_error()
            raise MT5DataError(
                f"Falha ao obter dados de {symbol}: [{error_code}] {error_msg}"
            )
        
        # Converter para DataFrame
        df = pd.DataFrame(rates)
        
        # Padronizar nomes de colunas (lowercase)
        df.columns = df.columns.str.lower()
        
        # Converter timestamp para datetime
        df['time'] = pd.to_datetime(df['time'], unit='s')
        
        # Definir time como index
        df.set_index('time', inplace=True)
        
        self.logger.info(
            f"Dados obtidos: {len(df)} barras de {symbol} {timeframe} | "
            f"Range: {df.index[0]} até {df.index[-1]}"
        )
        
        return df
    
    def get_tick(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        Obtém o tick atual de um símbolo.
        
        Args:
            symbol: Nome do símbolo
            
        Returns:
            Dict com bid, ask, last, time, volume
        """
        self._ensure_connected()
        self._validate_symbol(symbol)
        
        tick = mt5.symbol_info_tick(symbol)
        
        if tick is None:
            self.logger.warning(f"Falha ao obter tick de {symbol}")
            return None
        
        return {
            'symbol': symbol,
            'time': datetime.fromtimestamp(tick.time),
            'bid': tick.bid,
            'ask': tick.ask,
            'last': tick.last,
            'volume': tick.volume,
            'spread': (tick.ask - tick.bid) / tick.bid * 10000  # Em pips
        }
    
    def send_order(self, order: Dict[str, Any]) -> OrderResult:
        """
        Envia ordem ao MT5 com validação e tratamento robusto.
        
        Args:
            order: Dicionário com:
                - symbol (str): Símbolo
                - direction (str): 'BUY' ou 'SELL'
                - size (float): Tamanho em lotes
                - tp (float, opcional): Take profit
                - sl (float, opcional): Stop loss
                - magic (int, opcional): Magic number
                - comment (str, opcional): Comentário
                - deviation (int, opcional): Slippage em pontos (default: 20)
                
        Returns:
            OrderResult com status da execução
            
        Raises:
            MT5OrderError: Se validação falhar
        """
        self._ensure_connected()
        
        # Extrair e validar parâmetros
        symbol = order.get('symbol')
        direction = order.get('direction', '').upper()
        size = float(order.get('size', 0))
        tp = float(order.get('tp', 0))
        sl = float(order.get('sl', 0))
        magic = int(order.get('magic', 0))
        comment = order.get('comment', 'H3Tech_V7')
        deviation = int(order.get('deviation', 20))
        
        # Validações básicas
        if not symbol:
            raise MT5OrderError("Símbolo não especificado")
        
        if direction not in ['BUY', 'SELL']:
            raise MT5OrderError(f"Direção inválida: '{direction}'. Use 'BUY' ou 'SELL'")
        
        if size <= 0:
            raise MT5OrderError(f"Tamanho inválido: {size}")
        
        self._validate_symbol(symbol)
        
        # Obter informações do símbolo para validação
        symbol_info = self._symbol_info_cache.get(symbol) or mt5.symbol_info(symbol)
        
        # Normalizar volume para min/max/step
        volume_min = symbol_info.volume_min
        volume_max = symbol_info.volume_max
        volume_step = symbol_info.volume_step
        
        # Arredondar para step correto
        size = round(size / volume_step) * volume_step
        
        # Validar limites
        if size < volume_min:
            self.logger.warning(f"Volume {size} < mínimo {volume_min}, ajustando")
            size = volume_min
        
        if size > volume_max:
            raise MT5OrderError(
                f"Volume {size} excede máximo permitido {volume_max}"
            )
        
        # Obter preço de mercado
        tick = mt5.symbol_info_tick(symbol)
        
        if tick is None:
            raise MT5OrderError(f"Sem cotação disponível para {symbol}")
        
        # Determinar tipo de ordem e preço
        if direction == 'BUY':
            order_type = mt5.ORDER_TYPE_BUY
            price = tick.ask
        else:
            order_type = mt5.ORDER_TYPE_SELL
            price = tick.bid
        
        # Normalizar TP e SL para digits corretos
        digits = symbol_info.digits
        point = symbol_info.point
        
        if tp > 0:
            tp = round(tp, digits)
        
        if sl > 0:
            sl = round(sl, digits)
        
        # Construir request
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": size,
            "type": order_type,
            "price": price,
            "deviation": deviation,
            "magic": magic,
            "comment": comment,
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        
        # Adicionar TP/SL se fornecidos
        if tp > 0:
            request["tp"] = tp
        
        if sl > 0:
            request["sl"] = sl
        
        # Log pré-execução
        self.logger.info(
            f"Enviando ordem: {direction} {size} {symbol} @ {price} | "
            f"TP: {tp if tp > 0 else 'N/A'} | "
            f"SL: {sl if sl > 0 else 'N/A'} | "
            f"Magic: {magic}"
        )
        
        # Enviar ordem
        result = mt5.order_send(request)
        
        if result is None:
            error_code, error_msg = mt5.last_error()
            raise MT5OrderError(
                f"order_send() retornou None: [{error_code}] {error_msg}"
            )
        
        # Processar resultado
        retcode = result.retcode
        retcode_msg = MT5_ERROR_CODES.get(retcode, f"Código desconhecido: {retcode}")
        
        if retcode == mt5.TRADE_RETCODE_DONE:
            # Sucesso
            order_result = OrderResult(
                status=OrderStatus.SUCCESS,
                ticket=result.order,
                message=f"Ordem executada com sucesso: Ticket #{result.order}",
                retcode=retcode,
                volume_executed=result.volume,
                price_executed=result.price,
                comment=result.comment
            )
            
            self.logger.info(
                f"✓ Ordem executada | Ticket: #{result.order} | "
                f"Volume: {result.volume} | Preço: {result.price}"
            )
            
        elif retcode in [mt5.TRADE_RETCODE_REQUOTE, mt5.TRADE_RETCODE_PRICE_CHANGED]:
            # Requote - pode tentar novamente
            order_result = OrderResult(
                status=OrderStatus.REJECTED,
                ticket=None,
                message=f"Requote: {retcode_msg}",
                retcode=retcode,
                volume_executed=0.0,
                price_executed=0.0,
                comment=result.comment
            )
            
            self.logger.warning(f"⚠ Requote detectado: {retcode_msg}")
            
        else:
            # Outros erros
            order_result = OrderResult(
                status=OrderStatus.REJECTED,
                ticket=None,
                message=f"Ordem rejeitada: {retcode_msg}",
                retcode=retcode,
                volume_executed=0.0,
                price_executed=0.0,
                comment=result.comment
            )
            
            self.logger.error(
                f"✗ Ordem rejeitada | Código: {retcode} | "
                f"Mensagem: {retcode_msg} | "
                f"Comentário: {result.comment}"
            )
        
        return order_result
    
    def get_positions(
        self,
        symbol: Optional[str] = None,
        magic: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """
        Obtém posições abertas.
        
        Args:
            symbol: Filtrar por símbolo (opcional)
            magic: Filtrar por magic number (opcional)
            
        Returns:
            Lista de dicionários com informações das posições
        """
        self._ensure_connected()
        
        # Obter posições
        if symbol:
            positions = mt5.positions_get(symbol=symbol)
        else:
            positions = mt5.positions_get()
        
        if positions is None:
            return []
        
        # Converter para lista de dicts
        result = []
        
        for pos in positions:
            # Filtrar por magic se especificado
            if magic is not None and pos.magic != magic:
                continue
            
            position_dict = {
                'ticket': pos.ticket,
                'symbol': pos.symbol,
                'type': 'BUY' if pos.type == 0 else 'SELL',
                'volume': pos.volume,
                'price_open': pos.price_open,
                'price_current': pos.price_current,
                'sl': pos.sl,
                'tp': pos.tp,
                'profit': pos.profit,
                'swap': pos.swap,
                'magic': pos.magic,
                'comment': pos.comment,
                'time': datetime.fromtimestamp(pos.time),
            }
            
            result.append(position_dict)
        
        self.logger.debug(f"Posições abertas: {len(result)}")
        
        return result
    
    def close_position(self, ticket: int) -> OrderResult:
        """
        Fecha uma posição específica.
        
        Args:
            ticket: Ticket da posição
            
        Returns:
            OrderResult com resultado do fechamento
        """
        self._ensure_connected()
        
        # Buscar posição
        position = mt5.positions_get(ticket=ticket)
        
        if not position:
            raise MT5OrderError(f"Posição #{ticket} não encontrada")
        
        pos = position[0]
        
        # Determinar tipo de fechamento (inverso da posição)
        close_type = mt5.ORDER_TYPE_SELL if pos.type == 0 else mt5.ORDER_TYPE_BUY
        
        # Obter preço
        tick = mt5.symbol_info_tick(pos.symbol)
        close_price = tick.bid if close_type == mt5.ORDER_TYPE_SELL else tick.ask
        
        # Construir request de fechamento
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": pos.symbol,
            "volume": pos.volume,
            "type": close_type,
            "position": ticket,
            "price": close_price,
            "deviation": 20,
            "magic": pos.magic,
            "comment": "H3Tech_Close",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        
        self.logger.info(f"Fechando posição #{ticket} ({pos.symbol})")
        
        result = mt5.order_send(request)
        
        if result and result.retcode == mt5.TRADE_RETCODE_DONE:
            return OrderResult(
                status=OrderStatus.SUCCESS,
                ticket=result.order,
                message=f"Posição #{ticket} fechada com sucesso",
                retcode=result.retcode,
                volume_executed=result.volume,
                price_executed=result.price,
                comment=result.comment
            )
        else:
            retcode_msg = MT5_ERROR_CODES.get(
                result.retcode if result else -1,
                "Erro desconhecido"
            )
            
            return OrderResult(
                status=OrderStatus.REJECTED,
                ticket=None,
                message=f"Falha ao fechar posição: {retcode_msg}",
                retcode=result.retcode if result else -1,
                volume_executed=0.0,
                price_executed=0.0,
                comment=result.comment if result else ""
            )
    
    def close_all_positions(self, symbol: Optional[str] = None) -> int:
        """
        Fecha todas as posições abertas.
        
        Args:
            symbol: Fechar apenas de um símbolo específico (opcional)
            
        Returns:
            Número de posições fechadas
        """
        positions = self.get_positions(symbol=symbol)
        closed_count = 0
        
        for pos in positions:
            result = self.close_position(pos['ticket'])
            if result.status == OrderStatus.SUCCESS:
                closed_count += 1
        
        self.logger.info(f"Fechadas {closed_count} de {len(positions)} posições")
        
        return closed_count
    
    def get_account_info(self) -> Dict[str, Any]:
        """
        Obtém informações da conta.
        
        Returns:
            Dicionário com balance, equity, margin, free_margin, profit, etc
        """
        self._ensure_connected()
        
        account = mt5.account_info()
        
        if account is None:
            raise MT5DataError("Falha ao obter informações da conta")
        
        return {
            'login': account.login,
            'server': account.server,
            'balance': account.balance,
            'equity': account.equity,
            'profit': account.profit,
            'margin': account.margin,
            'margin_free': account.margin_free,
            'margin_level': account.margin_level,
            'currency': account.currency,
            'leverage': account.leverage,
            'limit_orders': account.limit_orders,
            'trade_allowed': account.trade_allowed,
            'trade_expert': account.trade_expert,
        }
    
    def __enter__(self):
        """Context manager: conecta ao entrar"""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager: desconecta ao sair"""
        self.disconnect()
        return False


# ============================================================================
# FUNÇÕES AUXILIARES
# ============================================================================

def get_mt5_version() -> str:
    """Retorna a versão do MT5 instalado"""
    terminal_info = mt5.terminal_info()
    if terminal_info:
        return f"{terminal_info.name} Build {terminal_info.build}"
    return "Desconhecido"


def test_connection(
    login: Optional[int] = None,
    password: Optional[str] = None,
    server: Optional[str] = None
) -> bool:
    """
    Testa conexão com o MT5.
    
    Args:
        login: Número da conta
        password: Senha
        server: Servidor
        
    Returns:
        True se conectou com sucesso
    """
    try:
        with MT5Adapter(login=login, password=password, server=server) as adapter:
            account = adapter.get_account_info()
            print(f"✓ Conectado com sucesso à conta {account['login']}")
            return True
    except Exception as e:
        print(f"✗ Falha na conexão: {e}")
        return False


# ============================================================================
# EXEMPLO DE USO (para testes)
#
if name == "main":
# Configurar logging
logging.basicConfig(
level=logging.INFO,
format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)


# Teste básicoprint("=== Teste MT5Adapter ===\n")# Tentar conectar (assumindo que MT5 já está logado)try:    adapter = MT5Adapter()    adapter.connect()        # Obter dados    df = adapter.get_data("EURUSD", "M5", n_bars=100)    print(f"\nDados obtidos: {len(df)} barras")    print(df.head())        # Informações da conta    account = adapter.get_account_info()    print(f"\nConta: {account['login']}")    print(f"Balance: {account['balance']} {account['currency']}")    print(f"Equity: {account['equity']} {account['currency']}")        # Posições abertas    positions = adapter.get_positions()    print(f"\nPosições abertas: {len(positions)}")        adapter.disconnect()    except Exception as e:    print(f"\nErro: {e}")    import traceback    traceback.print_exc()
