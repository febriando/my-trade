import pytest
import uuid
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.core.config import settings
from app.db.database import AsyncSessionLocal, init_db
from app.db.repositories.order_repository import OrderRepository
from app.models.order import OrderCreate


@pytest.fixture(autouse=True)
async def setup_database():
    await init_db()


@pytest.mark.asyncio
async def test_bridge_authentication_guard():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Request without header key
        res = await client.post("/api/v1/bridge/heartbeat", json={
            "request_id": "test-req",
            "timestamp": "2026-10-08T05:00:00Z",
            "account_id": "1001",
            "broker": "Demo",
            "server": "Demo",
            "balance": 1000.0,
            "equity": 1000.0,
            "margin": 0.0,
            "free_margin": 1000.0,
            "floating_profit": 0.0
        })
        assert res.status_code == 401


@pytest.mark.asyncio
async def test_bridge_heartbeat_and_account_sync():
    transport = ASGITransport(app=app)
    headers = {"X-Bridge-Key": settings.BRIDGE_API_KEY}
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "request_id": "hb-1001",
            "timestamp": "2026-10-08T05:00:00Z",
            "ea_version": "1.0.0",
            "account_id": "ACC_BRIDGE_TEST",
            "broker": "MetaQuotes-Demo",
            "server": "DemoServer",
            "currency": "USD",
            "leverage": 100,
            "balance": 12500.50,
            "equity": 12620.00,
            "margin": 240.00,
            "free_margin": 12380.00,
            "floating_profit": 119.50,
            "open_positions_count": 1
        }
        res = await client.post("/api/v1/bridge/heartbeat", json=payload, headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "OK"
        assert "server_time" in data


@pytest.mark.asyncio
async def test_bridge_positions_sync_and_reconciliation():
    transport = ASGITransport(app=app)
    headers = {"X-Bridge-Key": settings.BRIDGE_API_KEY}
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        pos_ticket = 91827364
        payload = {
            "request_id": "sync-pos-1",
            "timestamp": "2026-10-08T05:00:00Z",
            "account_id": "ACC_BRIDGE_TEST",
            "positions": [
                {
                    "ticket": pos_ticket,
                    "symbol": "XAUUSD",
                    "side": "BUY",
                    "volume": 0.20,
                    "open_price": 2655.00,
                    "current_price": 2660.00,
                    "stop_loss": 2645.00,
                    "take_profit": 2675.00,
                    "profit": 100.00,
                    "magic_number": 202601
                }
            ]
        }
        res = await client.post("/api/v1/bridge/positions/sync", json=payload, headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "SYNCHRONIZED"
        assert data["active_positions_count"] == 1

        # Now send empty positions list -> ticket should be marked closed
        payload_empty = {
            "request_id": "sync-pos-2",
            "timestamp": "2026-10-08T05:01:00Z",
            "account_id": "ACC_BRIDGE_TEST",
            "positions": []
        }
        res_empty = await client.post("/api/v1/bridge/positions/sync", json=payload_empty, headers=headers)
        assert res_empty.status_code == 200
        assert res_empty.json()["closed_reconciled_count"] == 1


@pytest.mark.asyncio
async def test_bridge_order_polling_and_execution_callback():
    transport = ASGITransport(app=app)
    headers = {"X-Bridge-Key": settings.BRIDGE_API_KEY}

    unique_key = f"ORD-POLL-{uuid.uuid4()}"
    account_id = "ACC_POLL_TEST"

    # Pre-create order with RISK_APPROVED status
    async with AsyncSessionLocal() as session:
        ord_repo = OrderRepository(session)
        created_ord = await ord_repo.create_order(OrderCreate(
            account_id=account_id,
            idempotency_key=unique_key,
            symbol="XAUUSD",
            side="BUY",
            order_type="MARKET",
            requested_volume=0.10,
            stop_loss=2650.0,
            take_profit=2680.0,
            magic_number=202601,
            comment="POLL_TEST"
        ), status="RISK_APPROVED")
        await session.commit()
        order_id = created_ord.id

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Poll pending orders
        poll_res = await client.get(f"/api/v1/bridge/orders/pending?account_id={account_id}", headers=headers)
        assert poll_res.status_code == 200
        orders = poll_res.json()["orders"]
        assert len(orders) >= 1
        matched = [o for o in orders if o["idempotency_key"] == unique_key]
        assert len(matched) == 1
        assert matched[0]["side"] == "BUY"

        # 2. Callback FILLED result
        callback_payload = {
            "request_id": order_id,
            "idempotency_key": unique_key,
            "account_id": account_id,
            "status": "FILLED",
            "retcode": 10009,
            "retcode_description": "TRADE_RETCODE_DONE",
            "ticket": 88332211,
            "symbol": "XAUUSD",
            "side": "BUY",
            "volume": 0.10,
            "price": 2660.10,
            "stop_loss": 2650.0,
            "take_profit": 2680.0,
            "error_message": None
        }
        exec_res = await client.post("/api/v1/bridge/orders/execution-result", json=callback_payload, headers=headers)
        assert exec_res.status_code == 200
        exec_data = exec_res.json()
        assert exec_data["status"] == "ACKNOWLEDGED"
        assert exec_data["order_status"] == "FILLED"
        assert exec_data["ticket"] == 88332211
