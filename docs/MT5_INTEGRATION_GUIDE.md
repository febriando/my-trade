# MetaTrader 5 (MT5) Bridge Integration Guide

This guide details how to install, configure, and operate the `TradingBridgeEA.mq5` execution bridge between MetaTrader 5 and the Python backend.

---

## 1. Prerequisites
- MetaTrader 5 Client Terminal (Windows 10/11 or Windows Server VPS)
- Demo account opened with your preferred broker (e.g., MetaQuotes-Demo, IC Markets, Exness, RoboForex)
- Running Python Backend (either locally on `http://127.0.0.1:8000` or on your VPS `http://<vps-ip>:8000`)

---

## 2. Enable WebRequest in MT5 Terminal
MetaTrader 5 strictly blocks outbound HTTP requests by default. You must whitelist the backend URL:

1. In MT5, open the top menu: **Tools** -> **Options** (or press `Ctrl + O`).
2. Select the **Expert Advisors** tab.
3. Check **Allow algorithmic trading**.
4. Check **Allow WebRequest for listed URL**.
5. Click the green `+` or double-click to add your backend bridge URL:
   - For local development: `http://127.0.0.1:8000`
   - For remote server: `http://<your-server-ip>:8000` (or `https://your-domain.com`)
6. Click **OK**.

> **Important**: If this step is omitted, `WebRequest()` will fail with error code `4014` (`ERR_FUNCTION_NOT_ALLOWED`).

---

## 3. Install the Expert Advisor
1. In MT5, open **File** -> **Open Data Folder**.
2. Navigate to `MQL5\Experts\`.
3. Copy `TradingBridgeEA.mq5` into this folder.
4. In MT5, open **MetaEditor** (`F4`), locate `TradingBridgeEA.mq5` in the Navigator tree, and click **Compile** (`F7`).
5. Ensure the compilation log displays `0 errors, 0 warnings`.
6. Return to MT5 terminal, find `TradingBridgeEA` under the **Navigator** pane (`Ctrl + N`) -> **Expert Advisors**.

---

## 4. Attach EA to Chart & Configure Inputs
1. Open the chart for the symbol you want to trade (e.g., `XAUUSD` or `EURUSD`).
2. Drag and drop `TradingBridgeEA` onto the chart.
3. In the **Common** tab, ensure **Allow Algo Trading** is checked.
4. In the **Inputs** tab, configure:
   - `InpBackendUrl`: `http://127.0.0.1:8000/api/v1/bridge`
   - `InpApiKey`: `mt5-bridge-secret-token-key-2026` (Must match `BRIDGE_API_KEY` in `.env`)
   - `InpHeartbeatSeconds`: `5` (Interval for account telemetry & liveness heartbeat)
   - `InpPollOrdersSeconds`: `2` (Polling interval for pending execution commands)
   - `InpMagicNumber`: `202601` (Unique identifier for this EA instance)
   - `InpMaxSlippage`: `20` (Allowed slippage deviation in points)
   - `InpVerboseLogs`: `true`
5. Click **OK**.
6. Verify the hat icon on the top-right of the chart is blue (active).

---

## 5. Verification Checklist
1. Check the **Experts** tab at the bottom of the MT5 terminal:
   ```text
   MT5 AUTOMATED TRADING SYSTEM - BRIDGE EA START
   Account: 10928374 | Broker: MetaQuotes-Demo
   Backend URL: http://127.0.0.1:8000/api/v1/bridge
   Magic Number: 202601
   [HEARTBEAT] OK: Balance=10000.00, Equity=10050.20, OpenPos=1
   ```
2. Open the Backend Console Dashboard in your browser: `http://localhost:8000/dashboard`.
3. Verify that the indicator turns green: `MT5: ONLINE`.
4. Balance, Equity, and Active Positions will synchronize within 5 seconds.
