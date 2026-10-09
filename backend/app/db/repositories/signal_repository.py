from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.db.models import SignalModel
from app.db.repositories.base_repository import BaseRepository
from app.models.signal import SignalCreate


class SignalRepository(BaseRepository[SignalModel]):
    def __init__(self, session: AsyncSession):
        super().__init__(SignalModel, session)

    async def create_signal(self, data: SignalCreate) -> SignalModel:
        signal = SignalModel(
            strategy_name=data.strategy_name,
            symbol=data.symbol,
            direction=data.direction,
            entry_price=data.entry_price,
            stop_loss=data.stop_loss,
            take_profit=data.take_profit,
            confidence=data.confidence,
            timeframe=data.timeframe,
            raw_payload=data.raw_payload or {},
            status="PENDING"
        )
        self.session.add(signal)
        await self.session.flush()
        await self.session.refresh(signal)
        return signal

    async def get_latest_signals(self, limit: int = 50) -> List[SignalModel]:
        stmt = select(SignalModel).order_by(desc(SignalModel.created_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def update_status(self, signal_id: str, status: str) -> Optional[SignalModel]:
        signal = await self.get_by_id(signal_id)
        if signal:
            signal.status = status
            await self.session.flush()
            await self.session.refresh(signal)
        return signal
