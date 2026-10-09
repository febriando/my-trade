from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, Query, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.redis import get_cached_value
from app.db.database import get_db
from app.db.repositories.account_repository import AccountRepository
from app.db.repositories.position_repository import PositionRepository
from app.db.repositories.order_repository import OrderRepository
from app.db.repositories.signal_repository import SignalRepository
from app.db.repositories.audit_repository import AuditRepository
from app.services.position_service import PositionService
from app.models.account import AccountResponse
from app.models.position import PositionResponse
from app.models.order import OrderResponse
from app.models.signal import SignalResponse
from app.models.risk import RiskEventCreate

router = APIRouter(tags=["Trading Management"])


@router.get("/account")
async def get_account_summary(
    account_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    target_id = account_id or settings.MT5_ACCOUNT_ID
    pos_svc = PositionService(db)
    summary = await pos_svc.get_portfolio_summary(target_id)
    last_hb = await get_cached_value("mt5:last_heartbeat")
    mt5_status = await get_cached_value(f"mt5:account:{target_id}:status") or "OFFLINE"

    summary["last_heartbeat"] = last_hb
    summary["mt5_connection"] = mt5_status
    summary["trading_mode"] = settings.TRADING_MODE
    summary["live_trading_enabled"] = settings.LIVE_TRADING_ENABLED
    return summary


@router.get("/positions")
async def list_positions(
    account_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    target_id = account_id or settings.MT5_ACCOUNT_ID
    pos_repo = PositionRepository(db)
    positions = await pos_repo.get_open_positions(target_id)
    return [
        {
            "id": p.id,
            "ticket": p.ticket,
            "symbol": p.symbol,
            "side": p.side,
            "volume": float(p.volume),
            "open_price": float(p.open_price),
            "current_price": float(p.current_price),
            "stop_loss": float(p.stop_loss) if p.stop_loss else None,
            "take_profit": float(p.take_profit) if p.take_profit else None,
            "profit": float(p.profit),
            "magic_number": p.magic_number,
            "opened_at": p.opened_at.isoformat()
        }
        for p in positions
    ]


@router.get("/orders")
async def list_orders(
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db)
):
    ord_repo = OrderRepository(db)
    orders = await ord_repo.get_recent_orders(limit=limit)
    return [
        {
            "id": o.id,
            "idempotency_key": o.idempotency_key,
            "symbol": o.symbol,
            "side": o.side,
            "volume": float(o.requested_volume),
            "filled_volume": float(o.filled_volume),
            "status": o.status,
            "stop_loss": float(o.stop_loss),
            "take_profit": float(o.take_profit),
            "comment": o.comment,
            "failure_reason": o.failure_reason,
            "created_at": o.created_at.isoformat()
        }
        for o in orders
    ]


@router.get("/signals")
async def list_signals(
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db)
):
    sig_repo = SignalRepository(db)
    signals = await sig_repo.get_latest_signals(limit=limit)
    return [
        {
            "id": s.id,
            "strategy_name": s.strategy_name,
            "symbol": s.symbol,
            "direction": s.direction,
            "entry_price": float(s.entry_price),
            "stop_loss": float(s.stop_loss),
            "take_profit": float(s.take_profit),
            "confidence": float(s.confidence),
            "timeframe": s.timeframe,
            "status": s.status,
            "created_at": s.created_at.isoformat()
        }
        for s in signals
    ]


@router.get("/risk")
async def get_risk_status(
    db: AsyncSession = Depends(get_db)
):
    audit_repo = AuditRepository(db)
    recent_events = await audit_repo.get_recent_risk_events(limit=10)

    return {
        "emergency_stop_engaged": settings.RISK_EMERGENCY_STOP,
        "trading_mode": settings.TRADING_MODE,
        "live_trading_enabled": settings.LIVE_TRADING_ENABLED,
        "limits": {
            "max_risk_per_trade_pct": settings.RISK_MAX_RISK_PER_TRADE_PCT,
            "max_daily_loss_pct": settings.RISK_MAX_DAILY_LOSS_PCT,
            "max_weekly_loss_pct": settings.RISK_MAX_WEEKLY_LOSS_PCT,
            "max_open_positions": settings.RISK_MAX_OPEN_POSITIONS,
            "max_exposure_per_symbol": settings.RISK_MAX_EXPOSURE_PER_SYMBOL,
            "max_total_exposure": settings.RISK_MAX_TOTAL_EXPOSURE,
            "max_spread_points": settings.RISK_MAX_SPREAD_POINTS,
        },
        "recent_breaches": [
            {
                "rule_name": e.rule_name,
                "severity": e.severity,
                "description": e.description,
                "created_at": e.created_at.isoformat()
            }
            for e in recent_events
        ]
    }


@router.post("/risk/emergency-stop")
async def toggle_emergency_stop(
    engage: bool = Query(..., description="True to engage emergency kill-switch, False to disengage"),
    db: AsyncSession = Depends(get_db)
):
    settings.RISK_EMERGENCY_STOP = engage
    audit_repo = AuditRepository(db)
    await audit_repo.log_risk_event(RiskEventCreate(
        rule_name="EMERGENCY_STOP_OVERRIDE",
        severity="CRITICAL" if engage else "INFO",
        description=f"Emergency stop set to {engage} via API override.",
        context={"engage": engage}
    ))
    await db.commit()
    return {
        "emergency_stop_engaged": settings.RISK_EMERGENCY_STOP,
        "message": "EMERGENCY STOP ENGAGED. Trading is halted." if engage else "Emergency stop disengaged."
    }
