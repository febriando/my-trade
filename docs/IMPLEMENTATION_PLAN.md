# Implementation Plan: 7-Phase Execution

## Phased Roadmap

### Phase 1: Foundation Setup
- [x] Workspace Initialization & Environment Architecture
- [x] Package Configuration (`requirements.txt`, Python 3.12, Docker, Compose)
- [ ] Core Settings (`app/core/config.py`) using Pydantic Settings
- [ ] Structured Logging (`app/core/logging.py`) with JSON/Console modes
- [ ] Database & Redis connection layer (`app/db/database.py`, `app/core/redis.py`)
- [ ] Application Entrypoint (`app/main.py`)
- [ ] Health & Status API routes (`app/api/routes/health.py`)
- [ ] Unit & Integration test suite for Phase 1
- **Phase 1 Acceptance**: Passing tests for health, config, DB/Redis initialization.

### Phase 2: Domain Models & Repositories
- [ ] SQLAlchemy 2.0 ORM Models (`app/db/models.py`)
- [ ] Pydantic Schemas (`app/models/account.py`, `signal.py`, `order.py`, `position.py`, `execution.py`)
- [ ] Database Repositories (`app/db/repositories/*.py`)
- [ ] Alembic migration environment
- [ ] Tests verifying ORM mapping, repositories, and state transitions.

### Phase 3: Strategy & Risk Engine
- [ ] Strategy Interface (`app/strategies/base.py`)
- [ ] Example Strategy (`app/strategies/example_strategy.py` - EMA Crossover + ATR volatility bands)
- [ ] Position Sizing Calculator (`app/risk/position_sizing.py` with tick value & margin formulas)
- [ ] Risk Rules & Protection Gates (`app/risk/limits.py`, `app/risk/manager.py`)
- [ ] Unit tests for sizing, drawdowns, emergency stops, exposure checks.

### Phase 4: MT5 Expert Advisor & Bridge Communication
- [ ] MQL5 Expert Advisor (`mt5/experts/TradingBridgeEA.mq5`)
- [ ] Bridge endpoints (`app/api/routes/bridge.py`):
  - Heartbeat & Account Telemetry
  - Active Positions Sync
  - Pending Order Polling
  - Order Execution Result Callback
- [ ] Bridge tests with simulated EA payloads.

### Phase 5: Order Execution Pipeline & Reconciliation
- [ ] Order Service (`app/services/order_service.py`) with Redis Idempotency locks
- [ ] Order Lifecycle Management (`CREATED` -> `VALIDATED` -> `RISK_APPROVED` -> `SENT` -> `ACKNOWLEDGED` -> `FILLED`)
- [ ] Position Service (`app/services/position_service.py`) & Reconciliation Engine
- [ ] Retry Mechanism for transient issues
- [ ] Tests for duplicate suppression, execution callbacks, discrepancy alerts.

### Phase 6: Backtesting Engine, Paper Trading & Corporate Dashboard
- [ ] Backtest Framework (`backtests/backtest_engine.py`) with slippage, spread, commission, and metrics
- [ ] Corporate Dashboard UI (`app/templates/dashboard.html`, `app/static/dashboard.js`, `app/static/style.css`)
- [ ] Monitoring endpoints (`/dashboard`, `/account`, `/positions`, `/orders`, `/signals`, `/risk`)
- [ ] End-to-end paper simulation.

### Phase 7: Deployment Documentation & Acceptance Verification
- [ ] Deployment guides (Windows VPS, Linux VPS, Docker)
- [ ] Complete `README.md`
- [ ] Full test suite execution & verification against all 17 Acceptance Criteria.
