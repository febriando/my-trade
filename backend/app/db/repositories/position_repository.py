from datetime import datetime, timezone
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from app.db.models import PositionModel
from app.db.repositories.base_repository import BaseRepository
from app.models.position import PositionSyncItem


class PositionRepository(BaseRepository[PositionModel]):
    def __init__(self, session: AsyncSession):
        super().__init__(PositionModel, session)

    async def get_by_ticket(self, ticket: int) -> Optional[PositionModel]:
        stmt = select(PositionModel).where(PositionModel.ticket == ticket)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_open_positions(self, account_id: str) -> List[PositionModel]:
        stmt = (
            select(PositionModel)
            .where(
                PositionModel.account_id == account_id,
                PositionModel.is_closed.is_(False)
            )
            .order_by(PositionModel.opened_at)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def upsert_synced_position(self, account_id: str, item: PositionSyncItem) -> PositionModel:
        pos = await self.get_by_ticket(item.ticket)
        if pos is None:
            open_dt = datetime.now(timezone.utc)
            if isinstance(item.open_time, datetime):
                open_dt = item.open_time
            elif isinstance(item.open_time, str):
                try:
                    open_dt = datetime.fromisoformat(item.open_time)
                except ValueError:
                    pass

            initial_sl = item.initial_stop_loss or item.stop_loss
            pos = PositionModel(
                account_id=account_id,
                ticket=item.ticket,
                symbol=item.symbol,
                side=item.side,
                volume=item.volume,
                open_price=item.open_price,
                current_price=item.current_price,
                stop_loss=item.stop_loss,
                take_profit=item.take_profit,
                initial_stop_loss=initial_sl,
                profit=item.profit,
                magic_number=item.magic_number,
                is_closed=False,
                opened_at=open_dt
            )
            self.session.add(pos)
        else:
            if pos.initial_stop_loss is None:
                pos.initial_stop_loss = item.initial_stop_loss or item.stop_loss
            pos.current_price = item.current_price
            pos.profit = item.profit
            pos.stop_loss = item.stop_loss
            pos.take_profit = item.take_profit
            pos.is_closed = False

        await self.session.flush()
        await self.session.refresh(pos)
        return pos

    async def mark_closed(self, ticket: int) -> Optional[PositionModel]:
        pos = await self.get_by_ticket(ticket)
        if pos and not pos.is_closed:
            pos.is_closed = True
            pos.closed_at = datetime.now(timezone.utc)
            await self.session.flush()
            await self.session.refresh(pos)
        return pos

    async def update_stop_loss(self, ticket: int, stop_loss: float, take_profit: Optional[float] = None) -> Optional[PositionModel]:
        pos = await self.get_by_ticket(ticket)
        if pos:
            pos.stop_loss = stop_loss
            if take_profit is not None:
                pos.take_profit = take_profit
            await self.session.flush()
            await self.session.refresh(pos)
        return pos
