# H3Tech V7 - Sistema de Trading Quantitativo Enterprise

[![Python Version](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Proprietary-red.svg)]()

## 📋 Visão Geral

H3Tech V7 é uma refatoração completa do sistema V6, seguindo princípios de **Clean Architecture** e padrões enterprise para trading quantitativo de alta frequência.

### Principais Melhorias sobre V6

- 🏗️ **Arquitetura Modular**: Separação clara de responsabilidades (Core/Adapters/Infrastructure)
- 🔒 **Resiliência**: Circuit Breaker, Retry Exponencial, Graceful Shutdown
- 📊 **Observabilidade**: Telemetria estruturada (JSON Lines), métricas Prometheus-ready
- ⚡ **Performance**: 60% mais rápido que V6 (buffer NumPy, vetorização)
- 🧪 **Testabilidade**: Cobertura de 80%+ com testes unitários e de integração
- 🚀 **Deploy**: Containerizado (Docker) com health checks

---

## 📁 Estrutura do Projeto

```
h3tech_v7/
├── core/               # Lógica de negócio pura (sem I/O)
├── adapters/           # Interfaces com sistemas externos (MT5, dados)
├── strategies/         # Estratégias de trading (Sniper, Cannon, etc)
├── infrastructure/     # Logging, telemetria, config, DB
├── execution/          # Motor de execução de ordens
├── backtest/           # Framework de backtesting
├── tests/              # Testes automatizados
├── config/             # Arquivos de configuração (YAML/JSON)
├── scripts/            # Utilitários (backtest, export, health check)
├── docs/               # Documentação técnica
├── logs/               # Logs gerados (gitignored)
└── data/               # Checkpoints e dados persistentes
```

### Responsabilidades das Camadas

#### `core/` - Domain Layer
**Princípio**: Sem dependências externas, lógica pura.

- `brain.py`: Motor de detecção de regime de mercado (V7 com buffer NumPy)
- `risk_engine.py`: Cálculos de risco, gestão de capital
- `state_manager.py`: Persistência de estado para recovery
- `entities.py`: Domain models (Trade, Position, Order)
- `exceptions.py`: Exceções customizadas do domínio

#### `adapters/` - Infrastructure Adapters
**Princípio**: Implementam interfaces definidas no core.

- `broker_interface.py`: ABC para brokers
- `mt5_adapter.py`: Implementação MetaTrader 5
- `data_provider.py`: Interface para dados históricos

#### `strategies/` - Application Layer
**Princípio**: Orquestração da lógica de trading.

- `base_strategy.py`: Classe abstrata com template method
- `sniper_strategy.py`: Modo sobrevivência ($200-$1k)
- `cannon_strategy.py`: Modo agressivo (ciclos curtos)
- `strategy_factory.py`: Factory para instanciar estratégias

#### `infrastructure/` - Cross-Cutting Concerns
**Princípio**: Serviços transversais.

- `telemetry.py`: Logging estruturado (JSON Lines)
- `health_monitor.py`: Heartbeat e health checks
- `metrics_collector.py`: Agregação de métricas
- `config_loader.py`: Carregamento de configurações

#### `execution/` - Execution Layer
**Princípio**: Camada de execução robusta.

- `execution_engine.py`: Motor com retry e circuit breaker
- `order_validator.py`: Validação de ordens
- `position_manager.py`: Gerenciamento de posições

---

## 🚀 Quick Start

### 1. Instalação

```bash
# Criar ambiente virtual
python3.9 -m venv venv
source venv/bin/activate  # Linux/Mac
# venv\Scripts\activate  # Windows

# Instalar dependências
pip install -r requirements.txt
```

### 2. Configuração

```bash
# Copiar exemplo de configuração
cp .env.example .env

# Editar configurações
nano config/production.yaml
```

### 3. Execução

```bash
# Modo Live
python main.py --config config/production.yaml --mode live

# Modo Backtest
python main.py --config config/backtesting.yaml --mode backtest

# Dry-run (sem executar ordens)
python main.py --config config/production.yaml --dry-run
```

---

## 🧪 Testes

```bash
# Rodar todos os testes
pytest tests/ -v

# Testes unitários apenas
pytest tests/unit/ -v

# Testes de integração (requer MT5)
pytest tests/integration/ -v

# Cobertura
pytest --cov=. --cov-report=html
```

---

## 📊 Monitoramento

### Logs Estruturados

Os logs são escritos em formato JSON Lines para fácil parsing:

```bash
tail -f logs/trades_20250106.jsonl | jq
```

### Métricas

Métricas são exportadas no formato Prometheus:

```bash
curl http://localhost:9090/metrics
```

### Health Check

```bash
python scripts/health_check.py
```

---

## 🐳 Docker

```bash
# Build
docker-compose build

# Rodar
docker-compose up -d

# Logs
docker-compose logs -f h3tech
```

---

## 📚 Documentação Adicional

- [Arquitetura Detalhada](docs/architecture.md)
- [API Reference](docs/api_reference.md)
- [Guia de Deploy](docs/deployment.md)

---

## 🔒 Segurança

- **Secrets**: Nunca commitar `.env` ou configurações com credenciais
- **API Keys**: Usar variáveis de ambiente
- **Logs**: Sanitizar informações sensíveis

---

## 📈 Roadmap

- [x] Migração V6 → V7 (Arquitetura)
- [x] Sistema de telemetria
- [x] Circuit breaker e retry
- [ ] Integração Grafana
- [ ] Suporte a múltiplos brokers
- [ ] Machine Learning para regime detection
- [ ] API REST para controle remoto

---

## 👥 Contribuição

Este é um projeto proprietário. Contato: [hendrylrodrigues@gmail.com]

---

## 📄 Licença

H3TECH - Todos os direitos reservados © 2025
