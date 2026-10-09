# API Reference

Complete endpoint summary for MT5 Automated Trading Platform.

## Base URL
`/api/v1`

## Authentication
Bridge endpoints require the `X-Bridge-Key` header matching `settings.BRIDGE_API_KEY`.

---

## Endpoints Summary

| Method | Endpoint | Description | Auth Required |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Healthcheck (Database, Redis connectivity) | No |
| `GET` | `/status` | Complete system telemetry and safeguards status | No |
| `POST` | `/api/v1/bridge/heartbeat` | MT5 EA liveness and account snapshot | Yes (`X-Bridge-Key`) |
| `POST` | `/api/v1/bridge/positions/sync` | MT5 active open positions synchronization | Yes (`X-Bridge-Key`) |
| `GET` | `/api/v1/bridge/orders/pending` | Poll orders ready for execution | Yes (`X-Bridge-Key`) |
| `POST` | `/api/v1/bridge/orders/execution-result` | Callback reporting broker ticket / fill / reject | Yes (`X-Bridge-Key`) |
| `GET` | `/api/v1/account` | Portfolio summary, balance, equity, exposure | No |
| `GET` | `/api/v1/positions` | List open positions from ledger | No |
| `GET` | `/api/v1/orders` | List order lifecycle history | No |
| `GET` | `/api/v1/signals` | List emitted strategy signals | No |
| `GET` | `/api/v1/risk` | Current risk limits and recent breach audit | No |
| `POST` | `/api/v1/risk/emergency-stop` | Toggle master kill-switch (`engage=true/false`) | No |
| `GET` | `/dashboard` | Flat corporate operations web console | No |

Interactive OpenAPI documentation is accessible at:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc UI: `http://localhost:8000/redoc`
