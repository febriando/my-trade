from typing import Optional, List, Dict, Any
import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.repositories.signal_repository import SignalRepository
from app.models.signal import SignalCreate, SignalResponse
from app.models.risk import SymbolSpec
from app.models.order import OrderResponse
from app.strategies.base import BaseStrategy
from app.services.order_service import OrderService


class SignalService:
    """
    Evaluates strategies against market data and hands approved signals to OrderService.
    """
    def __init__(self, session: AsyncSession):
        self.session = session
        self.signal_repo = SignalRepository(session)
        self.order_service = OrderService(session)

    async def evaluate_strategy_and_order(
        self,
        strategy: BaseStrategy,
        symbol: str,
        df: pd.DataFrame,
        account_id: str,
        spec: SymbolSpec,
        spread_points: float = 10.0,
        daily_loss_amount: float = 0.0
    ) -> Dict[str, Any]:
        signal_proposal = strategy.analyze(symbol, df)
        if not signal_proposal:
            return {"status": "NO_SIGNAL", "signal": None, "order": None}

        # Save proposed signal in database
        saved_signal = await self.signal_repo.create_signal(signal_proposal)
        await self.session.commit()

        # Send to Order Service for risk gating & execution queueing
        order, risk_res = await self.order_service.process_signal_to_order(
            signal=signal_proposal,
            account_id=account_id,
            spec=spec,
            spread_points=spread_points,
            daily_loss_amount=daily_loss_amount
        )

        status = "ORDER_CREATED" if order else "RISK_REJECTED"
        await self.signal_repo.update_status(saved_signal.id, status="APPROVED" if order else "REJECTED")
        await self.session.commit()

        return {
            "status": status,
            "signal_id": saved_signal.id,
            "order_id": order.id if order else None,
            "risk_result": risk_res.model_dump()
        }
