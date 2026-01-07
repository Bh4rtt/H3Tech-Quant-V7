#!/usr/bin/env python3
"""
H3Tech V7 - Entry Point Principal
==================================
Sistema de Trading Quantitativo Modular Enterprise

Uso:
    python main.py --config config/production.yaml
    python main.py --mode backtest --config config/backtesting.yaml
"""

import sys
import argparse
import logging
from pathlib import Path

# Imports das camadas
from infrastructure.config_loader import ConfigLoader
from infrastructure.telemetry import TelemetryCollector
from infrastructure.health_monitor import HealthMonitor
from adapters.mt5_adapter import MT5Adapter
from strategies.strategy_factory import StrategyFactory
from execution.execution_engine import ExecutionEngine


def setup_logging(log_dir: Path):
    """Configura logging estruturado"""
    log_dir.mkdir(exist_ok=True)
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        handlers=[
            logging.FileHandler(log_dir / 'h3tech_v7.log'),
            logging.StreamHandler(sys.stdout)
        ]
    )


def main():
    parser = argparse.ArgumentParser(description='H3Tech V7 Trading System')
    parser.add_argument('--config', type=str, required=True, help='Caminho do arquivo de configuração')
    parser.add_argument('--mode', type=str, default='live', choices=['live', 'backtest', 'paper'])
    parser.add_argument('--dry-run', action='store_true', help='Simula execução sem enviar ordens')
    
    args = parser.parse_args()
    
    # Setup
    setup_logging(Path('./logs'))
    logger = logging.getLogger(__name__)
    
    logger.info("="*60)
    logger.info("H3TECH V7 - INICIANDO SISTEMA")
    logger.info("="*60)
    logger.info(f"Modo: {args.mode.upper()}")
    logger.info(f"Config: {args.config}")
    
    try:
        # TODO: Implementar lógica principal aqui
        # 1. Carregar configurações
        # 2. Inicializar adapters
        # 3. Criar estratégia
        # 4. Loop principal
        
        logger.info("Sistema inicializado com sucesso")
        logger.info("Aguardando sinais de mercado...")
        
    except KeyboardInterrupt:
        logger.info("\nShutdown solicitado pelo usuário")
    except Exception as e:
        logger.critical(f"Erro fatal: {e}", exc_info=True)
        return 1
    
    logger.info("Sistema encerrado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
