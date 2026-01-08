"""
H3Tech V7 - Main Trading System Entry Point.
Architecture Overview:
1. Infrastructure: ConfigManager, EventBus
2. Core: PortfolioManager, RiskEngine, MarketRegimeDetector
3. Adapters: MT5Adapter (broker connection)
4. Strategies: SniperStrategy, CannonStrategy
5. Main Loop: Data fetching, analysis, strategy execution
"""

import sys
import time
import signal
import threading
from typing import Dict, Any, Optional, List
from datetime import datetime
import logging
from pathlib import Path

# Configuração de Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('h3tech_v7.log', encoding='utf-8')
    ]
)
logger = logging.getLogger("H3Tech.Main")

class H3TechTradingSystem:
    """Orquestrador principal do Sistema H3Tech V7."""
    
    def __init__(self, config_path: str = 'config.json'):
        self.config_path = Path(config_path)
        self.is_running = False
        self.shutdown_requested = False
        self.main_thread: Optional[threading.Thread] = None
        
        # Componentes
        self.config_manager = None
        self.event_bus = None
        self.portfolio_manager = None
        self.risk_engine = None
        self.market_regime_detector = None
        self.mt5_adapter = None
        self.strategies: List[Any] = []
        
        # Parâmetros padrão
        self.trading_symbol = 'EURUSD'
        self.loop_interval = 1.0
        
        # Estatísticas
        self.stats = {
            'start_time': None,
            'total_cycles': 0,
            'successful_cycles': 0,
            'failed_cycles': 0,
            'last_error': None
        }

    def initialize(self) -> bool:
        """Inicializa todos os componentes na ordem correta."""
        logger.info("=" * 60)
        logger.info("H3Tech V7 - Inicializando Sistema")
        logger.info("=" * 60)
        
        try:
            # 1. Config Manager
            logger.info("1. Carregando Configurações...")
            self._initialize_config_manager()
            
            # 2. Infraestrutura Core
            logger.info("2. Inicializando Core (Bus, Portfolio, Risk)...")
            from core.event_bus import EventBus
            from core.portfolio_manager import PortfolioManager
            from core.risk_engine import RiskEngine
            from core.kill_switch import KillSwitch

            self.event_bus = EventBus.instance()
            self.portfolio_manager = PortfolioManager.instance()
            self.risk_engine = RiskEngine.instance()
            KillSwitch.instance() # Inicializa o KillSwitch

            # 3. MT5 Adapter
            logger.info("3. Conectando ao MT5...")
            if not self._initialize_mt5_adapter():
                return False
            
            # 4. Brain (Cérebro)
            logger.info("4. Inicializando Brain...")
            self._initialize_market_regime_detector()
            
            # 5. Estratégias
            logger.info("5. Contratando Estratégias...")
            self._initialize_strategies()
            
            # Load params
            self.trading_symbol = self.config_manager.get('trading.symbol', 'EURUSD')
            self.loop_interval = self.config_manager.get_float('system.loop_interval', 1.0)
            
            # Handlers de sinal (Ctrl+C)
            signal.signal(signal.SIGINT, self._signal_handler)
            signal.signal(signal.SIGTERM, self._signal_handler)
            
            logger.info("=" * 60)
            logger.info("H3Tech V7 - Sistema Pronto para Combate")
            logger.info("=" * 60)
            return True
            
        except Exception as e:
            logger.critical(f"Falha fatal na inicialização: {e}", exc_info=True)
            return False

    def _initialize_config_manager(self) -> None:
        from infrastructure.config_manager import ConfigManager
        self.config_manager = ConfigManager.instance()
        
        # Cria um config dummy se não existir, para não crashar
        if not self.config_path.exists():
            logger.warning(f"Arquivo {self.config_path} não encontrado. Usando defaults.")
            # Aqui poderíamos criar o arquivo, mas vamos deixar o sistema rodar com defaults
        else:
            self.config_manager.load_config(self.config_path)

    def _initialize_mt5_adapter(self) -> bool:
        try:
            from adapters.mt5_adapter import MT5Adapter
            self.mt5_adapter = MT5Adapter()
            if not self.mt5_adapter.connect():
                logger.error("Falha ao conectar no MT5")
                return False
            
            # Sincroniza saldo inicial
            account = self.mt5_adapter.get_account_info()
            if account:
                self.portfolio_manager.set_total_capital(account.get('balance', 10000.0))
                self.risk_engine.update_equity(account.get('equity', 10000.0))
            return True
        except Exception as e:
            logger.error(f"Erro no Adapter: {e}")
            return False

    def _initialize_market_regime_detector(self) -> None:
        try:
            from core.brain import MarketRegimeDetector
            self.market_regime_detector = MarketRegimeDetector(
                config_manager=self.config_manager,
                event_bus=self.event_bus
            )
        except Exception as e:
            logger.error(f"Erro ao iniciar Brain: {e}")

    def _initialize_strategies(self) -> None:
        """Inicializa Sniper e Cannon com os nomes de arquivo corretos."""
        try:
            # Importando dos arquivos que você renomeou
            from strategies.sniper_strategy import SniperStrategy
            from strategies.cannon_strategy import CannonStrategy
            
            symbol = self.config_manager.get('trading.symbol', 'EURUSD')
            
            # Instancia Sniper
            sniper = SniperStrategy(
                name="Sniper_Alpha",
                symbol=symbol,
                magic_number=1001,
                adapter=self.mt5_adapter,
                brain=self.market_regime_detector,
                risk_engine=self.risk_engine,
                portfolio_manager=self.portfolio_manager,
                event_bus=self.event_bus
            )
            self.strategies.append(sniper)
            
            # Instancia Cannon
            cannon = CannonStrategy(
                name="Cannon_Beta",
                symbol=symbol,
                magic_number=2002,
                adapter=self.mt5_adapter,
                brain=self.market_regime_detector,
                risk_engine=self.risk_engine,
                portfolio_manager=self.portfolio_manager,
                event_bus=self.event_bus
            )
            self.strategies.append(cannon)
            
            # Alocação de Capital (Default 50/50 se não houver config)
            total_cap = self.portfolio_manager.get_total_capital()
            self.portfolio_manager.allocate_capital(sniper.name, total_cap * 0.5)
            self.portfolio_manager.allocate_capital(cannon.name, total_cap * 0.5)

            # Ativar
            for strategy in self.strategies:
                strategy.activate()
                
        except Exception as e:
            logger.error(f"Erro ao inicializar estratégias: {e}", exc_info=True)

    def _signal_handler(self, signum, frame):
        logger.warning("Sinal de parada recebido. Iniciando shutdown gracioso...")
        self.shutdown_requested = True

    def start(self):
        if not self.is_running:
            self.is_running = True
            self.stats['start_time'] = datetime.now()
            
            # Roda o loop na thread principal para simplificar o tratamento de Ctrl+C
            logger.info("Iniciando Loop Principal de Trading...")
            self._main_loop()

    def _main_loop(self):
        cycle_count = 0
        from core.kill_switch import KillSwitch
        kill_switch = KillSwitch.instance()

        while self.is_running and not self.shutdown_requested:
            cycle_count += 1
            start_time = time.time()
            
            try:
                # 1. Checagem de Segurança
                if not kill_switch.can_trade():
                    logger.warning("KILL SWITCH ATIVO. Trading pausado.")
                    time.sleep(5)
                    continue

                # 2. Dados de Mercado (M5 para análise, Tick para preço atual)
                symbol = self.trading_symbol
                df_m5 = self.mt5_adapter.get_data(symbol, "M5", 200)
                tick = self.mt5_adapter.get_tick(symbol)
                
                if df_m5 is None or df_m5.empty or tick is None:
                    logger.warning("Dados de mercado indisponíveis. Tentando reconectar...")
                    self.mt5_adapter.connect()
                    time.sleep(1)
                    continue
                
                current_price = tick['last']

                # 3. Análise de Regime (Brain)
                regime_metrics = self.market_regime_detector.analyze(df_m5)
                
                # 4. Atualizar Risco (Equity Atual)
                account = self.mt5_adapter.get_account_info()
                if account:
                    self.risk_engine.update_equity(account['equity'])

                # 5. Executar Estratégias
                for strategy in self.strategies:
                    if strategy.is_active:
                        strategy.on_market_data(df_m5, current_price, regime_metrics)

                # 6. Estatísticas
                self.stats['successful_cycles'] += 1

                # Log periódico
                if cycle_count % 60 == 0:
                    self._log_status(cycle_count, regime_metrics)

            except KeyboardInterrupt:
                self.shutdown_requested = True
                break
            except Exception as e:
                self.stats['failed_cycles'] += 1
                logger.error(f"Erro no ciclo {cycle_count}: {e}")
                
            # Controle de Loop (Sleep preciso)
            elapsed = time.time() - start_time
            sleep_time = max(0, self.loop_interval - elapsed)
            time.sleep(sleep_time)

        self.stop()

    def _log_status(self, cycle, metrics):
        acc = self.mt5_adapter.get_account_info()
        logger.info(
            f"STATUS | Ciclo {cycle} | "
            f"Equity: {acc.get('equity', 0):.2f} | "
            f"Regime: {metrics.regime_type.value} (Score: {metrics.score:.2f})"
        )

    def stop(self):
        logger.info("Desligando sistema...")
        self.is_running = False
        
        # Desativar estratégias
        for strat in self.strategies:
            strat.deactivate()
            
        # Desconectar MT5
        if self.mt5_adapter:
            self.mt5_adapter.disconnect()
            
        logger.info("Sistema desligado com sucesso.")

def main():
    system = H3TechTradingSystem()
    if system.initialize():
        system.start()

if __name__ == "__main__":
    main()