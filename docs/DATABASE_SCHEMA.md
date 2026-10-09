# Database Schema Specification

PostgreSQL relational schema designed for durability, strict constraints, and auditability:

```text
Table: accounts
- id: UUID (Primary Key)
- account_id: VARCHAR(64) UNIQUE NOT NULL (e.g., MT5 Login ID)
- broker: VARCHAR(128) NOT NULL
- server: VARCHAR(128) NOT NULL
- currency: VARCHAR(10) NOT NULL DEFAULT 'USD'
- leverage: INTEGER NOT NULL DEFAULT 100
- balance: NUMERIC(18, 4) NOT NULL DEFAULT 0
- equity: NUMERIC(18, 4) NOT NULL DEFAULT 0
- margin: NUMERIC(18, 4) NOT NULL DEFAULT 0
- free_margin: NUMERIC(18, 4) NOT NULL DEFAULT 0
- floating_profit: NUMERIC(18, 4) NOT NULL DEFAULT 0
- updated_at: TIMESTAMP WITH TIME ZONE NOT NULL

Table: symbols
- id: UUID (PK)
- name: VARCHAR(32) UNIQUE NOT NULL (e.g., XAUUSD, EURUSD)
- description: VARCHAR(255)
- digits: INTEGER NOT NULL DEFAULT 2
- point: NUMERIC(18, 8) NOT NULL DEFAULT 0.01
- tick_size: NUMERIC(18, 8) NOT NULL DEFAULT 0.01
- tick_value: NUMERIC(18, 8) NOT NULL DEFAULT 1.0
- contract_size: NUMERIC(18, 4) NOT NULL DEFAULT 100.0
- min_lot: NUMERIC(10, 4) NOT NULL DEFAULT 0.01
- max_lot: NUMERIC(10, 4) NOT NULL DEFAULT 100.0
- lot_step: NUMERIC(10, 4) NOT NULL DEFAULT 0.01
- is_active: BOOLEAN NOT NULL DEFAULT TRUE

Table: strategies
- id: UUID (PK)
- name: VARCHAR(64) UNIQUE NOT NULL
- description: TEXT
- is_active: BOOLEAN NOT NULL DEFAULT TRUE
- parameters: JSONB NOT NULL DEFAULT '{}'
- created_at: TIMESTAMP WITH TIME ZONE NOT NULL

Table: signals
- id: UUID (PK)
- strategy_id: UUID (FK -> strategies.id)
- symbol: VARCHAR(32) NOT NULL
- direction: VARCHAR(10) NOT NULL (BUY | SELL)
- entry_price: NUMERIC(18, 6) NOT NULL
- stop_loss: NUMERIC(18, 6) NOT NULL
- take_profit: NUMERIC(18, 6) NOT NULL
- confidence: NUMERIC(5, 4) NOT NULL DEFAULT 1.0
- timeframe: VARCHAR(10) NOT NULL DEFAULT 'M15'
- status: VARCHAR(20) NOT NULL DEFAULT 'PENDING' (PENDING, APPROVED, REJECTED, EXECUTED)
- raw_payload: JSONB
- created_at: TIMESTAMP WITH TIME ZONE NOT NULL

Table: orders
- id: UUID (PK)
- signal_id: UUID (FK -> signals.id, NULLABLE)
- account_id: VARCHAR(64) NOT NULL
- idempotency_key: VARCHAR(128) UNIQUE NOT NULL
- symbol: VARCHAR(32) NOT NULL
- side: VARCHAR(10) NOT NULL (BUY | SELL)
- order_type: VARCHAR(20) NOT NULL DEFAULT 'MARKET'
- requested_volume: NUMERIC(10, 4) NOT NULL
- filled_volume: NUMERIC(10, 4) NOT NULL DEFAULT 0
- stop_loss: NUMERIC(18, 6) NOT NULL
- take_profit: NUMERIC(18, 6) NOT NULL
- magic_number: INTEGER NOT NULL DEFAULT 0
- comment: VARCHAR(64)
- status: VARCHAR(30) NOT NULL DEFAULT 'CREATED' 
  # CREATED -> VALIDATED -> RISK_APPROVED -> SENT -> ACKNOWLEDGED -> FILLED | REJECTED | CANCELLED | FAILED
- failure_reason: TEXT
- created_at: TIMESTAMP WITH TIME ZONE NOT NULL
- updated_at: TIMESTAMP WITH TIME ZONE NOT NULL

Table: executions
- id: UUID (PK)
- order_id: UUID (FK -> orders.id)
- ticket: BIGINT NOT NULL
- broker_order_id: VARCHAR(64)
- symbol: VARCHAR(32) NOT NULL
- side: VARCHAR(10) NOT NULL
- volume: NUMERIC(10, 4) NOT NULL
- price: NUMERIC(18, 6) NOT NULL
- commission: NUMERIC(18, 4) NOT NULL DEFAULT 0
- swap: NUMERIC(18, 4) NOT NULL DEFAULT 0
- executed_at: TIMESTAMP WITH TIME ZONE NOT NULL

Table: positions
- id: UUID (PK)
- account_id: VARCHAR(64) NOT NULL
- ticket: BIGINT UNIQUE NOT NULL
- symbol: VARCHAR(32) NOT NULL
- side: VARCHAR(10) NOT NULL
- volume: NUMERIC(10, 4) NOT NULL
- open_price: NUMERIC(18, 6) NOT NULL
- current_price: NUMERIC(18, 6) NOT NULL
- stop_loss: NUMERIC(18, 6)
- take_profit: NUMERIC(18, 6)
- profit: NUMERIC(18, 4) NOT NULL DEFAULT 0
- magic_number: INTEGER NOT NULL DEFAULT 0
- is_closed: BOOLEAN NOT NULL DEFAULT FALSE
- opened_at: TIMESTAMP WITH TIME ZONE NOT NULL
- closed_at: TIMESTAMP WITH TIME ZONE

Table: risk_events
- id: UUID (PK)
- rule_name: VARCHAR(64) NOT NULL
- severity: VARCHAR(20) NOT NULL (INFO | WARNING | BREACH | CRITICAL)
- description: TEXT NOT NULL
- context: JSONB NOT NULL DEFAULT '{}'
- created_at: TIMESTAMP WITH TIME ZONE NOT NULL

Table: audit_logs
- id: UUID (PK)
- entity_type: VARCHAR(64) NOT NULL
- entity_id: VARCHAR(64) NOT NULL
- action: VARCHAR(64) NOT NULL
- actor: VARCHAR(64) NOT NULL
- payload: JSONB NOT NULL DEFAULT '{}'
- created_at: TIMESTAMP WITH TIME ZONE NOT NULL
```
