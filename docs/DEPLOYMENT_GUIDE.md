# Deployment Guide: Production & Cloud Environments

This document details production deployment procedures across Windows VPS, Linux VPS, and Docker Container environments.

---

## 1. Architecture Topology

```text
[ Windows VPS / Terminal Host ]            [ Linux / Docker Cloud VPS ]
 ┌───────────────────────────┐              ┌───────────────────────────┐
 │   MetaTrader 5 Client     │              │      FastAPI Backend      │
 │             │             │   TLS/HTTP   │   (Logic & Risk Engine)   │
 │    TradingBridgeEA.mq5    │ ───────────> │             │             │
 └───────────────────────────┘              └──────┬──────────────┬─────┘
                                                   │              │
                                                   ▼              ▼
                                              PostgreSQL        Redis
```

---

## 2. Docker Compose Deployment (Recommended for Cloud / Linux VPS)

### Step 1: Clone and Configure Environment
```bash
git clone <your-repo-url> trading-system
cd trading-system
cp .env.example .env
nano .env
```
Ensure you update:
- `SECRET_KEY`: Generate a random 64-char key (`openssl rand -hex 32`)
- `BRIDGE_API_KEY`: Strong token shared between backend and EA
- `POSTGRES_PASSWORD`: Secure database password
- `LIVE_TRADING_ENABLED`: Kept `false` until demo verification passes.

### Step 2: Build and Launch Services
```bash
docker compose up -d --build
```

### Step 3: Verify Health
```bash
docker compose ps
docker compose logs -f backend
curl http://localhost:8000/api/v1/health
```

### Step 4: Reverse Proxy & SSL (Nginx + Let's Encrypt)
Expose the backend through Nginx with HTTPS on port 443:
```nginx
server {
    server_name trade-api.yourdomain.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    listen 443 ssl;
    ssl_certificate /etc/letsencrypt/live/trade-api.yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/trade-api.yourdomain.com/privkey.pem;
}
```

---

## 3. Windows VPS Co-located Deployment

When running both MT5 and Python Backend on the same Windows VPS:

### Step 1: Install Python & uv
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
$env:Path = "$HOME\.local\bin;$env:Path"
uv python install 3.12
```

### Step 2: Create Virtualenv and Install Dependencies
```powershell
uv venv backend/.venv --python 3.12
& "$HOME\.local\bin\uv.exe" pip install -r backend/requirements.txt --python backend/.venv/Scripts/python.exe
```

### Step 3: Run as a Windows Service (NSSM)
Use NSSM (Non-Sucking Service Manager) to run Uvicorn continuously in the background:
```powershell
nssm install TradingBackend "C:\wamp64\www\my-trade\backend\.venv\Scripts\python.exe" "-m uvicorn app.main:app --host 127.0.0.1 --port 8000"
nssm set TradingBackend AppDirectory "C:\wamp64\www\my-trade\backend"
nssm start TradingBackend
```

---

## 4. Live Trading Safeguard Protocol
Before enabling live trading with real capital:
1. Run paper/demo tests for minimum 14 consecutive trading days.
2. Confirm 0 reconciliation discrepancies.
3. Validate order execution latency < 250ms.
4. Set in `.env`:
   ```bash
   TRADING_MODE=LIVE
   LIVE_TRADING_ENABLED=true
   ```
5. Restart backend services.
