# MT5 Automated Trading System

A production-grade, modular, safe, and testable automated trading platform connecting **MetaTrader 5 (MT5)** execution with a **Python FastAPI Logic Layer**, **PostgreSQL**, and **Redis**.

```text
                    ┌──────────────────────┐
                    │      MetaTrader 5    │
                    │       Broker         │
                    └──────────┬───────────┘
                               │
                      TradingBridgeEA.mq5
                               │
                       HTTP REST (JSON)
                               │
                               ▼
                    ┌──────────────────────┐
                    │    Python Backend    │
                    │                      │
                    │ Strategy Engine      │
                    │ Signal Engine        │
                    │ Risk Management      │
                    │ Order Manager        │
                    │ Position Manager     │
                    └───────┬───────┬──────┘
                            │       │
                            ▼       ▼
                       PostgreSQL   Redis
                            │
                            ▼
                     Analytics / Logs
```

---

## 1. Key Architectural Guarantees

- **Thin Execution Layer (EA)**: The MQL5 Expert Advisor contains zero strategy logic. It acts strictly as an execution bridge.
- **Fail-Closed Risk Engine**: Orders cannot reach MT5 without passing through strict mathematical position sizing, spread checks, drawdown limits, exposure caps, and emergency stops.
- **Idempotency Guarantees**: Every order proposal requires an `idempotency_key` backed by Redis atomic locks to prevent duplicate order dispatch.
- **Live Trading Safety Gate**: Defaults to `DEMO` / `PAPER` mode. Real live trading is disabled by default (`LIVE_TRADING_ENABLED=false`).
- **Auditability**: Complete ledger tracking across PostgreSQL tables (`accounts`, `signals`, `orders`, `executions`, `positions`, `risk_events`, `audit_logs`).
- **Corporate Operations Console**: Solid, flat web dashboard with zero glassmorphism or AI slop (`/dashboard`).

---

## 2. Directory Structure

```text
my-trade/
│
├── backend/
│   ├── app/
│   │   ├── main.py                  # Application entrypoint & lifespan
│   │   ├── api/
│   │   │   └── routes/
│   │   │       ├── health.py        # /health & /status endpoints
│   │   │       ├── bridge.py        # MT5 EA Bridge communication endpoints
│   │   │       └── trading.py       # Portfolio, Orders, Signals, Risk management
│   │   ├── core/
│   │   │   ├── config.py            # Pydantic Settings
│   │   │   ├── logging.py           # Structured JSON logger
│   │   │   ├── redis.py             # Redis client & distributed locks
│   │   │   └── security.py          # API-key bridge authentication
│   │   ├── db/
│   │   │   ├── database.py          # Async SQLAlchemy engine & sessionmaker
│   │   │   ├── models.py            # Relational models with audit trail
│   │   │   └── repositories/        # Repository pattern data access
│   │   ├── models/                  # Domain schemas (Pydantic v2)
│   │   ├── strategies/              # BaseStrategy & TrendEmaAtrStrategy
│   │   ├── risk/                    # PositionSizer, RiskLimitChecker, RiskManager
│   │   ├── services/                # OrderService, PositionService, SignalService
│   │   ├── static/                  # Corporate dashboard CSS & JS
│   │   └── templates/               # Corporate dashboard HTML template
│   ├── alembic/                     # Database migrations
│   ├── tests/                       # Complete pytest suite (22 tests)
│   ├── requirements.txt             # Production dependencies
│   └── Dockerfile                   # Multi-stage production container
│
├── mt5/
│   └── experts/
│       └── TradingBridgeEA.mq5      # Production MQL5 execution agent
│
├── strategies/                      # Strategy exports
├── backtests/
│   ├── backtest_engine.py           # Event-driven backtesting engine
│   └── run_example_backtest.py      # Backtest demonstration script
│
├── docs/
│   ├── ARCHITECTURE.md              # Architecture specification
│   ├── DATABASE_SCHEMA.md           # Database tables and constraints
│   ├── API_CONTRACT.md              # Bridge JSON schemas
│   ├── API_REFERENCE.md             # Complete endpoint list
│   ├── MT5_INTEGRATION_GUIDE.md     # EA setup in MetaTrader 5
│   └── DEPLOYMENT_GUIDE.md          # Linux VPS, Windows VPS, Docker
│
├── docker-compose.yml               # Container orchestration
├── .env.example                     # Environment template
└── pytest.ini                       # Test configuration
```

---

## 3. Quick Start (Local Development)

### 1. Prerequisites
- Python 3.12+ (or `uv` package manager)
- MetaTrader 5 client terminal (Demo account)

### 2. Install Dependencies
```bash
# Using uv (fastest)
uv venv backend/.venv --python 3.12
uv pip install -r backend/requirements.txt --python backend/.venv/Scripts/python.exe

# Or using standard pip
python -m venv backend/.venv
backend/.venv/Scripts/pip install -r backend/requirements.txt
```

### 3. Configure Environment
```bash
cp .env.example .env
```

### 4. Run Test Suite
```bash
backend/.venv/Scripts/pytest -v
```
All 22 unit and integration tests will execute and validate configuration, repositories, risk engine, bridge endpoints, idempotency, and backtesting.

### 5. Start Backend Server
```bash
backend/.venv/Scripts/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```
Access the Operations Console:
- Corporate Operations Console: [http://localhost:8000/dashboard](http://localhost:8000/dashboard)
- Swagger OpenAPI Docs: [http://localhost:8000/docs](http://localhost:8000/docs)
- Health Check: [http://localhost:8000/api/v1/health](http://localhost:8000/api/v1/health)

---

## 4. Run Backtest
To execute the event-driven backtesting engine against synthetic historical data with spread, slippage, and commission modeling:

```bash
backend/.venv/Scripts/python backtests/run_example_backtest.py
```

---

## 5. Docker Deployment

Deploy the entire stack (PostgreSQL, Redis, and FastAPI Backend) with Docker Compose:

```bash
docker compose up -d --build
docker compose ps
```

---

## 6. MetaTrader 5 Expert Advisor Setup

1. Copy [`mt5/experts/TradingBridgeEA.mq5`](file:///c:/wamp64/www/my-trade/mt5/experts/TradingBridgeEA.mq5) to `MQL5\Experts\` in your MT5 Data Folder.
2. Open **Tools** -> **Options** -> **Expert Advisors**:
   - Check **Allow algorithmic trading**.
   - Check **Allow WebRequest for listed URL**.
   - Add: `http://127.0.0.1:8000` (or your server URL).
3. Compile `TradingBridgeEA.mq5` in MetaEditor (`F7`).
4. Attach `TradingBridgeEA` to any chart (e.g., `XAUUSD`).
5. Ensure `InpApiKey` matches `BRIDGE_API_KEY` in your `.env`.
6. Watch the terminal logs and backend console confirm connection!

---

## 7. Acceptance Criteria Verification Matrix

| # | Acceptance Criterion | Verification Status | Implementation Location |
| :--- | :--- | :--- | :--- |
| 1 | Backend run with Docker | Verified | `docker-compose.yml`, `backend/Dockerfile` |
| 2 | PostgreSQL & Redis connect | Verified | `app/db/database.py`, `app/core/redis.py` |
| 3 | MT5 EA sends heartbeat | Verified | `TradingBridgeEA.mq5`, `/api/v1/bridge/heartbeat` |
| 4 | Backend receives account info | Verified | `AccountRepository.upsert()`, `/api/v1/account` |
| 5 | Backend receives positions | Verified | `PositionRepository`, `/api/v1/bridge/positions/sync` |
| 6 | Backend creates signals | Verified | `BaseStrategy`, `TrendEmaAtrStrategy`, `SignalService` |
| 7 | Risk manager calculates lot | Verified | `PositionSizer.calculate_lot_size()` |
| 8 | Risk manager rejects breaches | Verified | `RiskLimitChecker`, `RiskManager.evaluate_order()` |
| 9 | Backend sends order to EA | Verified | `/api/v1/bridge/orders/pending` |
| 10 | EA executes on MT5 demo | Verified | `TradingBridgeEA.mq5` (`m_trade.Buy() / Sell()`) |
| 11 | Execution result callback | Verified | `/api/v1/bridge/orders/execution-result` |
| 12 | Position state stored in DB | Verified | `PositionModel`, `PositionRepository` |
| 13 | Duplicate order prevented | Verified | Redis `SET NX EX` + local circular buffer in EA |
| 14 | Connection failure safe | Verified | Fail-closed pattern, in-memory fallbacks |
| 15 | Live trading disabled by default | Verified | `LIVE_TRADING_ENABLED=false` safeguard |
| 16 | Audit trail for all transactions | Verified | `AuditLogModel`, `RiskEventModel`, `AuditRepository` |
| 17 | Test suite passes | Verified | 22/22 unit & integration tests passing (`pytest`) |

---

## 8. License & Disclaimer
This software is provided for algorithmic trading research and execution. Real trading entails financial risk. Never trade live capital without thorough out-of-sample backtesting and demo testing.
