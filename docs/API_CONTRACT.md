# API Contract Specification

All MT5 Bridge and Management endpoints are exposed under `/api/v1` and protected via `X-Bridge-Key` or `Authorization: Bearer <token>`.

## 1. Bridge Endpoints (MT5 EA <-> Backend)

### POST `/api/v1/bridge/heartbeat`
Used by MT5 EA to signal liveness, transmit account status, and broker telemetry.
**Request**:
```json
{
  "request_id": "a3b6f272-9a3d-4c3d-bc8e-2895ec0f612d",
  "timestamp": "2026-10-08T04:45:00Z",
  "ea_version": "1.0.0",
  "account_id": "10928374",
  "broker": "MetaQuotes-Demo",
  "server": "MetaQuotes-Demo",
  "currency": "USD",
  "leverage": 100,
  "balance": 10000.00,
  "equity": 10050.25,
  "margin": 150.00,
  "free_margin": 9900.25,
  "floating_profit": 50.25,
  "open_positions_count": 1
}
```
**Response (200 OK)**:
```json
{
  "status": "OK",
  "server_time": "2026-10-08T04:45:00.125Z",
  "active_commands": 0
}
```

---

### POST `/api/v1/bridge/positions/sync`
Transmits active open positions from MT5 for ledger reconciliation.
**Request**:
```json
{
  "request_id": "c1f721bc-d183-4ee2-bb79-3d0d34d61c6b",
  "timestamp": "2026-10-08T04:45:00Z",
  "account_id": "10928374",
  "positions": [
    {
      "ticket": 98234123,
      "symbol": "XAUUSD",
      "side": "BUY",
      "volume": 0.10,
      "open_price": 2660.10,
      "current_price": 2662.50,
      "stop_loss": 2650.00,
      "take_profit": 2680.00,
      "profit": 24.00,
      "magic_number": 202601,
      "open_time": "2026-10-08T04:30:00Z"
    }
  ]
}
```
**Response (200 OK)**:
```json
{
  "status": "SYNCHRONIZED",
  "reconciliation_status": "MATCH",
  "discrepancies": []
}
```

---

### GET `/api/v1/bridge/orders/pending?account_id=10928374`
Polled by EA on timer interval to retrieve pending execution dispatches.
**Response (200 OK)**:
```json
{
  "orders": [
    {
      "request_id": "b3e9a112-78d1-411a-a111-923891d120a1",
      "idempotency_key": "ORD-20261008-0001",
      "command": "ORDER_SEND",
      "symbol": "XAUUSD",
      "side": "BUY",
      "volume": 0.10,
      "order_type": "MARKET",
      "stop_loss": 2650.00,
      "take_profit": 2680.00,
      "magic_number": 202601,
      "comment": "EMA_CROSS_V1"
    }
  ]
}
```

---

### POST `/api/v1/bridge/orders/execution-result`
Transmitted by EA after terminal trade execution confirms or rejects the order.
**Request**:
```json
{
  "request_id": "b3e9a112-78d1-411a-a111-923891d120a1",
  "idempotency_key": "ORD-20261008-0001",
  "account_id": "10928374",
  "status": "FILLED",
  "retcode": 10009,
  "retcode_description": "TRADE_RETCODE_DONE",
  "ticket": 98234123,
  "symbol": "XAUUSD",
  "side": "BUY",
  "volume": 0.10,
  "price": 2660.15,
  "stop_loss": 2650.00,
  "take_profit": 2680.00,
  "execution_time": "2026-10-08T04:45:01Z",
  "error_message": null
}
```
**Response (200 OK)**:
```json
{
  "status": "ACKNOWLEDGED",
  "order_status": "FILLED"
}
```

## 2. Platform Management Endpoints
- `GET /api/v1/health`
- `GET /api/v1/status`
- `GET /api/v1/account`
- `GET /api/v1/positions`
- `GET /api/v1/orders`
- `GET /api/v1/signals`
- `GET /api/v1/risk`
- `POST /api/v1/signals` (Trigger manual/algorithmic evaluation)
- `POST /api/v1/risk/emergency-stop` (Engage immediate master kill-switch)
