# Architecture Specification: MT5 Automated Trading Platform

## 1. System Overview

The system is designed with a strict decoupled boundary between **Logic** and **Execution**:
- **MT5 (MetaTrader 5)** functions exclusively as the **Execution Layer**, submitting market data, receiving explicit execution commands, handling broker interactions (fill, requote, slippage, margin checks), and returning verified confirmation tickets.
- **Python Backend** functions as the central **Logic & Decision Layer**, orchestrating strategy calculations, signal validation, portfolio risk constraints, order lifecycle state machine, and persistence.

```text
                     ┌───────────────────────────────┐
                     │         MetaTrader 5          │
                     │  Broker Trade Server / Engine │
                     └───────────────┬───────────────┘
                                     │
                             TradingBridgeEA.mq5
                                     │
                      HTTP REST (API-Key, JSON, TLS)
                                     │
                                     ▼
                     ┌───────────────────────────────┐
                     │        FastAPI Backend        │
                     │  ┌─────────────────────────┐  │
                     │  │    Bridge Controller    │  │
                     │  └────────────┬────────────┘  │
                     │               │               │
                     │  ┌────────────▼────────────┐  │
                     │  │      Strategy Engine    │  │
                     │  └────────────┬────────────┘  │
                     │               │               │
                     │  ┌────────────▼────────────┐  │
                     │  │   Risk Manager (Gates)  │  │
                     │  └────────────┬────────────┘  │
                     │               │               │
                     │  ┌────────────▼────────────┐  │
                     │  │   Order Manager & State │  │
                     │  └────────────┬────────────┘  │
                     │               │               │
                     │  ┌────────────▼────────────┐  │
                     │  │    Execution Adapter    │  │
                     │  └────────────┬────────────┘  │
                     └───────────────┼───────────────┘
                                     │
                        ┌────────────┴────────────┐
                        ▼                         ▼
             ┌─────────────────────┐   ┌─────────────────────┐
             │     PostgreSQL      │   │        Redis        │
             │   (Durable State,   │   │  (Idempotency Locks,│
             │  Audit Trails, Log) │   │ Heartbeats, Caches) │
             └─────────────────────┘   └─────────────────────┘
```

## 2. Component Separation & SOLID Design

1. **Market Data Layer**: Ingests, normalizes, and feeds OHLCV bar and tick updates into strategies and indicators.
2. **Strategy Layer**: Implements `BaseStrategy`. Consumes historical / incoming market series, returns `Signal` proposals. Strategy contains zero broker logic and cannot place orders directly.
3. **Risk Management Layer**: Enforces mandatory risk gates:
   - Dynamic lot sizing based on account equity, stop distance, contract size, and tick value.
   - Max risk per trade, max daily/weekly loss limits.
   - Total exposure and max open positions limits.
   - Spread filter, trading session hours, and consecutive loss cooldown.
   - Master kill-switch (`EMERGENCY_STOP`) and `LIVE_TRADING_ENABLED=false` safeguard.
4. **Order Manager**: Maintains strict order state lifecycle (`CREATED` -> `VALIDATED` -> `RISK_APPROVED` -> `SENT` -> `ACKNOWLEDGED` -> `FILLED` / `REJECTED`).
5. **Execution Adapter**: Formulates idempotent execution commands dispatched to MT5 EA.
6. **Position Manager & Reconciliation**: Synchronizes broker open positions against internal ledger, raising reconciliation alerts on any discrepancy.
7. **Storage Layer**: PostgreSQL for acid-compliant audit and history; Redis for atomic locks and ephemeral telemetry.
