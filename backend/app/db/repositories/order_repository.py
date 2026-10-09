from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.db.models import OrderModel
from app.db.repositories.base_repository import BaseRepository
from app.models.order import OrderCreate


class OrderRepository(BaseRepository[OrderModel]):
    def __init__(self, session: AsyncSession):
        super().__init__(OrderModel, session)

    async def get_by_idempotency_key(self, idempotency_key: str) -> Optional[OrderModel]:
        stmt = select(OrderModel).where(OrderModel.idempotency_key == idempotency_key)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def create_order(self, data: OrderCreate, status: str = "CREATED") -> OrderModel:
        order = OrderModel(
            signal_id=data.signal_id,
            account_id=data.account_id,
            idempotency_key=data.idempotency_key,
            symbol=data.symbol,
            side=data.side,
            order_type=data.order_type,
            requested_volume=data.requested_volume,
            stop_loss=data.stop_loss,
            take_profit=data.take_profit,
            magic_number=data.magic_number,
            comment=data.comment,
            status=status
        )
        self.session.add(order)
        await self.session.flush()
        await self.session.refresh(order)
        return order

    async def get_pending_orders(self, account_id: str) -> List[OrderModel]:
        stmt = (
            select(OrderModel)
            .where(
                OrderModel.account_id == account_id,
                OrderModel.status.in_(["RISK_APPROVED", "SENT"])
            )
            .order_by(OrderModel.created_at)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def has_pending_modify_for_ticket(self, account_id: str, ticket: int) -> bool:
        stmt = (
            select(OrderModel)
            .where(
                OrderModel.account_id == account_id,
                OrderModel.comment == f"MODIFY:{ticket}",
                OrderModel.status.in_(["RISK_APPROVED", "SENT"])
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().first() is not None

    async def get_recent_orders(self, limit: int = 50) -> List[OrderModel]:
        stmt = select(OrderModel).order_by(desc(OrderModel.created_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def update_status(
        self,
        order_id: str,
        status: str,
        filled_volume: Optional[float] = None,
        failure_reason: Optional[str] = None
    ) -> Optional[OrderModel]:
        order = await self.get_by_id(order_id)
        if order:
            order.status = status
            if filled_volume is not None:
                order.filled_volume = filled_volume
            if failure_reason is not None:
                order.failure_reason = failure_reason
            await self.session.flush()
            await self.session.refresh(order)
        return order
