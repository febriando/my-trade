import uuid
from typing import Optional, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.logging import logger
from app.core.redis import set_idempotency_key
from app.db.models import OrderModel
from app.db.repositories.order_repository import OrderRepository
from app.db.repositories.audit_repository import AuditRepository
from app.models.signal import SignalCreate
from app.models.order import OrderCreate
from app.models.risk import (
    SymbolSpec,
    RiskEvaluationRequest,
    RiskEvaluationResult,
    AuditLogCreate
)
from app.risk.manager import RiskManager


class OrderService:
    """
    Coordinates order creation, risk evaluation, idempotency guarantees,
    and state transitions.
    """
    def __init__(self, session: AsyncSession):
        self.session = session
        self.order_repo = OrderRepository(session)
        self.risk_mgr = RiskManager(session)
        self.audit_repo = AuditRepository(session)

    async def process_signal_to_order(
        self,
        signal: SignalCreate,
        account_id: str,
        spec: SymbolSpec,
        spread_points: float = 10.0,
        daily_loss_amount: float = 0.0
    ) -> Tuple[Optional[OrderModel], RiskEvaluationResult]:
        """
        Ingest signal, execute risk validation, calculate lot size, and create order.
        If risk evaluation fails: order is NOT created.
        """
        # 1. Evaluate Risk
        req = RiskEvaluationRequest(
            account_id=account_id,
            symbol=signal.symbol,
            side=signal.direction,
            entry_price=signal.entry_price,
            stop_loss=signal.stop_loss,
            take_profit=signal.take_profit,
            spread_points=spread_points
        )

        risk_res = await self.risk_mgr.evaluate_order(
            req=req,
            spec=spec,
            daily_loss_amount=daily_loss_amount
        )

        if not risk_res.is_approved:
            logger.warning(
                f"Trade rejected by Risk Engine: {risk_res.rejection_reasons}",
                extra={"account_id": account_id, "symbol": signal.symbol, "strategy": signal.strategy_name}
            )
            return None, risk_res

        # 2. Acquire Idempotency Lock
        idempotency_key = f"ORD-{signal.strategy_name}-{signal.symbol}-{int(signal.entry_price * 100)}-{uuid.uuid4().hex[:8]}"
        acquired = await set_idempotency_key(idempotency_key, "PENDING", ttl_seconds=600)
        if not acquired:
            logger.error(f"Duplicate order prevented by Idempotency Lock: {idempotency_key}")
            risk_res.is_approved = False
            risk_res.rejection_reasons.append("Duplicate order detected by idempotency lock.")
            return None, risk_res

        # 3. Create Order in RISK_APPROVED status
        order_in = OrderCreate(
            account_id=account_id,
            idempotency_key=idempotency_key,
            symbol=signal.symbol,
            side=signal.direction,
            order_type="MARKET",
            requested_volume=risk_res.calculated_volume,
            stop_loss=signal.stop_loss,
            take_profit=signal.take_profit,
            magic_number=settings.MT5_MAGIC_NUMBER,
            comment=signal.strategy_name[:31]
        )

        order = await self.order_repo.create_order(order_in, status="RISK_APPROVED")

        # 4. Record Audit Log
        await self.audit_repo.log_action(AuditLogCreate(
            entity_type="ORDER",
            entity_id=order.id,
            action="RISK_APPROVED",
            actor="SYSTEM_ORDER_SERVICE",
            payload={
                "idempotency_key": idempotency_key,
                "volume": risk_res.calculated_volume,
                "strategy": signal.strategy_name,
                "risk_amount": risk_res.risk_amount_currency
            }
        ))

        await self.session.commit()
        return order, risk_res

    async def update_order_status(
        self,
        order_id: str,
        status: str,
        filled_volume: Optional[float] = None,
        failure_reason: Optional[str] = None
    ) -> Optional[OrderModel]:
        order = await self.order_repo.update_status(
            order_id=order_id,
            status=status,
            filled_volume=filled_volume,
            failure_reason=failure_reason
        )
        if order:
            await self.audit_repo.log_action(AuditLogCreate(
                entity_type="ORDER",
                entity_id=order.id,
                action=f"STATUS_{status}",
                actor="SYSTEM_ORDER_SERVICE",
                payload={"status": status, "failure_reason": failure_reason}
            ))
            await self.session.commit()
        return order
