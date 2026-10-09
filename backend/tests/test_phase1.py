import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.core.config import settings
from app.core.redis import set_idempotency_key, get_cached_value, set_cached_value
from app.db.database import check_db_health, init_db


@pytest.mark.asyncio
async def test_settings_safeguards():
    assert settings.LIVE_TRADING_ENABLED is False, "LIVE_TRADING_ENABLED must default to False"
    assert settings.TRADING_MODE in ["BACKTEST", "PAPER", "DEMO", "LIVE"]
    assert settings.API_V1_STR == "/api/v1"
    assert settings.RISK_MAX_RISK_PER_TRADE_PCT <= 0.05


@pytest.mark.asyncio
async def test_database_initialization_and_health():
    await init_db()
    is_healthy = await check_db_health()
    assert is_healthy is True


@pytest.mark.asyncio
async def test_redis_idempotency_and_fallback():
    key = "test-order-key-12345"
    first_acquired = await set_idempotency_key(key, "PROCESSING")
    assert first_acquired is True

    # Duplicate acquisition must fail
    second_acquired = await set_idempotency_key(key, "DUPLICATE")
    assert second_acquired is False

    await set_cached_value("test_cache_key", "value_1")
    val = await get_cached_value("test_cache_key")
    assert val == "value_1"


@pytest.mark.asyncio
async def test_api_root_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ONLINE"
        assert data["service"] == settings.PROJECT_NAME


@pytest.mark.asyncio
async def test_health_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "database" in data
        assert "redis" in data


@pytest.mark.asyncio
async def test_status_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/status")
        assert response.status_code == 200
        data = response.json()
        assert data["trading_mode"] == settings.TRADING_MODE
        assert data["live_trading_enabled"] is False
        assert "mt5" in data
        assert data["mt5"]["account_id"] == settings.MT5_ACCOUNT_ID
