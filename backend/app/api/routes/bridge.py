from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel

from app.core.config import settings
from app.core.logging import logger
from app.core.security import verify_bridge_api_key
from app.core.redis import set_cached_value
from app.db.database import get_db
from app.db.models import ExecutionModel
from app.db.repositories.account_repository import AccountRepository
from app.db.repositories.position_repository import PositionRepository
from app.db.repositories.order_repository import OrderRepository
from app.db.repositories.audit_repository import AuditRepository
from app.models.account import AccountCreate
from app.models.position import PositionSyncItem
from app.models.order import OrderCommand
from app.models.execution import ExecutionCallback
from app.models.risk import AuditLogCreate

router = APIRouter(prefix="/bridge", tags=["MT5 Bridge"])


class HeartbeatPayload(BaseModel):
    request_id: str
    timestamp: datetime | str
    ea_version: str = "1.0.0"
    account_id: str
    broker: str
    server: str
    currency: str = "USD"
    leverage: int = 100
    balance: float
    equity: float
    margin: float
    free_margin: float
    floating_profit: float
    open_positions_count: int = 0


class PositionsSyncPayload(BaseModel):
    request_id: str
    timestamp: datetime | str
    account_id: str
    positions: List[PositionSyncItem]


@router.post("/heartbeat")
async def receive_heartbeat(
    payload: HeartbeatPayload,
    db: AsyncSession = Depends(get_db),
    _: str = Depends(verify_bridge_api_key)
):
    now_utc = datetime.now(timezone.utc).isoformat()
    await set_cached_value("mt5:last_heartbeat", now_utc, ttl_seconds=settings.MT5_HEARTBEAT_TIMEOUT_SECONDS * 2)
    await set_cached_value(f"mt5:account:{payload.account_id}:status", "ONLINE", ttl_seconds=settings.MT5_HEARTBEAT_TIMEOUT_SECONDS * 2)

    acc_repo = AccountRepository(db)
    await acc_repo.upsert(AccountCreate(
        account_id=payload.account_id,
        broker=payload.broker,
        server=payload.server,
        currency=payload.currency,
        leverage=payload.leverage,
        balance=payload.balance,
        equity=payload.equity,
        margin=payload.margin,
        free_margin=payload.free_margin,
        floating_profit=payload.floating_profit,
    ))
    await db.commit()

    ord_repo = OrderRepository(db)
    pending_orders = await ord_repo.get_pending_orders(payload.account_id)

    return {
        "status": "OK",
        "server_time": now_utc,
        "active_commands": len(pending_orders)
    }


@router.post("/positions/sync")
async def sync_positions(
    payload: PositionsSyncPayload,
    db: AsyncSession = Depends(get_db),
    _: str = Depends(verify_bridge_api_key)
):
    pos_repo = PositionRepository(db)
    incoming_tickets = set()

    for item in payload.positions:
        incoming_tickets.add(item.ticket)
        await pos_repo.upsert_synced_position(payload.account_id, item)

    # Reconcile existing open positions: mark closed if absent in MT5 snapshot
    existing_open = await pos_repo.get_open_positions(payload.account_id)
    closed_tickets = []
    for pos in existing_open:
        if pos.ticket not in incoming_tickets:
            await pos_repo.mark_closed(pos.ticket)
            closed_tickets.append(pos.ticket)

    await db.commit()

    return {
        "status": "SYNCHRONIZED",
        "reconciliation_status": "MATCH",
        "active_positions_count": len(payload.positions),
        "closed_reconciled_count": len(closed_tickets),
        "discrepancies": []
    }


@router.get("/orders/pending")
async def get_pending_orders(
    account_id: str = Query(..., description="MT5 Account Number"),
    db: AsyncSession = Depends(get_db),
    _: str = Depends(verify_bridge_api_key)
):
    ord_repo = OrderRepository(db)
    pending_models = await ord_repo.get_pending_orders(account_id)
    
    commands: List[OrderCommand] = []
    for ord_model in pending_models:
        commands.append(OrderCommand(
            request_id=ord_model.id,
            idempotency_key=ord_model.idempotency_key,
            command="ORDER_SEND",
            symbol=ord_model.symbol,
            side=ord_model.side,
            volume=float(ord_model.requested_volume),
            order_type=ord_model.order_type,
            stop_loss=float(ord_model.stop_loss),
            take_profit=float(ord_model.take_profit),
            magic_number=ord_model.magic_number,
            comment=ord_model.comment
        ))
        if ord_model.status == "RISK_APPROVED":
            await ord_repo.update_status(ord_model.id, status="SENT")

    await db.commit()
    return {"orders": commands}


@router.post("/orders/execution-result")
async def record_execution_result(
    callback: ExecutionCallback,
    db: AsyncSession = Depends(get_db),
    _: str = Depends(verify_bridge_api_key)
):
    ord_repo = OrderRepository(db)
    audit_repo = AuditRepository(db)

    order = await ord_repo.get_by_idempotency_key(callback.idempotency_key)
    if not order:
        order = await ord_repo.get_by_id(callback.request_id)

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order not found for idempotency key {callback.idempotency_key}"
        )

    # Verify transition
    if order.status == "FILLED":
        return {"status": "ALREADY_FILLED", "order_status": "FILLED"}

    new_status = callback.status
    if callback.status == "FILLED" and callback.ticket is not None:
        exec_model = ExecutionModel(
            order_id=order.id,
            ticket=callback.ticket,
            symbol=callback.symbol,
            side=callback.side,
            volume=callback.volume,
            price=callback.price or float(order.stop_loss),
            executed_at=datetime.now(timezone.utc)
        )
        db.add(exec_model)
        await ord_repo.update_status(order.id, status="FILLED", filled_volume=callback.volume)
    else:
        await ord_repo.update_status(
            order.id,
            status=new_status,
            failure_reason=f"[{callback.retcode}] {callback.retcode_description}: {callback.error_message or ''}"
        )

    await audit_repo.log_action(AuditLogCreate(
        entity_type="ORDER_EXECUTION",
        entity_id=order.id,
        action=new_status,
        actor="MT5_EA",
        payload=callback.model_dump()
    ))

    await db.commit()
    return {
        "status": "ACKNOWLEDGED",
        "order_status": new_status,
        "order_id": order.id,
        "ticket": callback.ticket
    }
