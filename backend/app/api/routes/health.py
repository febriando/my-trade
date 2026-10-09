from datetime import datetime, timezone
from fastapi import APIRouter
from app.core.config import settings
from app.core.redis import check_redis_health, get_cached_value
from app.db.database import check_db_health

router = APIRouter(tags=["Health & Status"])


@router.get("/health")
async def health_check():
    db_ok = await check_db_health()
    redis_ok = await check_redis_health()
    overall = "healthy" if db_ok else "degraded"

    return {
        "status": overall,
        "database": db_ok,
        "redis": redis_ok,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


@router.get("/status")
async def system_status():
    db_ok = await check_db_health()
    redis_ok = await check_redis_health()
    last_heartbeat = await get_cached_value("mt5:last_heartbeat")

    return {
        "project": settings.PROJECT_NAME,
        "version": "1.0.0",
        "environment": settings.ENVIRONMENT,
        "trading_mode": settings.TRADING_MODE,
        "live_trading_enabled": settings.LIVE_TRADING_ENABLED,
        "emergency_stop_engaged": settings.RISK_EMERGENCY_STOP,
        "mt5": {
            "account_id": settings.MT5_ACCOUNT_ID,
            "broker": settings.MT5_BROKER,
            "server": settings.MT5_SERVER,
            "magic_number": settings.MT5_MAGIC_NUMBER,
            "last_heartbeat": last_heartbeat,
        },
        "infrastructure": {
            "database_connected": db_ok,
            "redis_connected": redis_ok
        },
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
