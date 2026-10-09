from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
import uuid
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import logger
from app.core.redis import get_cached_value
from app.db.repositories.order_repository import OrderRepository
from app.db.repositories.position_repository import PositionRepository
from app.db.repositories.audit_repository import AuditRepository
from app.models.position import PositionSyncItem
from app.models.order import OrderCreate
from app.models.risk import AuditLogCreate, SymbolSpec


class TrailingStopService:
    """
    Evaluates open positions for automated Break-Even locking and dynamic Trailing Stop.
    Enforces fail-safe bounds, preventing duplicate modification spam.
    """
    def __init__(self, session: AsyncSession):
        self.session = session
        self.ord_repo = OrderRepository(session)
        self.pos_repo = PositionRepository(session)
        self.audit_repo = AuditRepository(session)

    async def get_symbol_spec(self, symbol: str) -> SymbolSpec:
        spec_json = await get_cached_value(f"market:{symbol}:spec")
        if spec_json:
            try:
                return SymbolSpec.model_validate_json(spec_json)
            except Exception:
                pass

        sym_upper = symbol.upper()
        if "XAU" in sym_upper or "GOLD" in sym_upper:
            return SymbolSpec(
                name=symbol,
                point=0.01,
                digits=2,
                tick_size=0.01,
                tick_value=1.0,
                contract_size=100.0,
                min_lot=0.01,
                max_lot=50.0,
                lot_step=0.01
            )
        elif "JPY" in sym_upper:
            return SymbolSpec(
                name=symbol,
                point=0.001,
                digits=3,
                tick_size=0.001,
                tick_value=1.0,
                contract_size=100000.0,
                min_lot=0.01,
                max_lot=50.0,
                lot_step=0.01
            )
        else:
            return SymbolSpec(
                name=symbol,
                point=0.00001,
                digits=5,
                tick_size=0.00001,
                tick_value=1.0,
                contract_size=100000.0,
                min_lot=0.01,
                max_lot=50.0,
                lot_step=0.01
            )

    async def evaluate_and_enqueue(
        self,
        account_id: str,
        positions: List[PositionSyncItem]
    ) -> List[Dict[str, Any]]:
        if not settings.TRAILING_STOP_ENABLED:
            return []

        enqueued_actions: List[Dict[str, Any]] = []

        for pos in positions:
            action = await self.evaluate_position(account_id, pos)
            if action:
                enqueued_actions.append(action)

        if enqueued_actions:
            await self.session.commit()

        return enqueued_actions

    async def evaluate_position(
        self,
        account_id: str,
        pos: PositionSyncItem
    ) -> Optional[Dict[str, Any]]:
        # Guard: Check if a modify command is already pending in the pipeline for this ticket
        has_pending = await self.ord_repo.has_pending_modify_for_ticket(account_id, pos.ticket)
        if has_pending:
            return None

        spec = await self.get_symbol_spec(pos.symbol)
        point = spec.point if spec.point > 0 else 0.01
        digits = spec.digits

        side = pos.side.upper()
        entry = float(pos.open_price)
        current = float(pos.current_price)
        current_sl = float(pos.stop_loss) if (pos.stop_loss is not None and pos.stop_loss > 0) else None
        current_tp = float(pos.take_profit) if (pos.take_profit is not None and pos.take_profit > 0) else 0.0
        profit = float(pos.profit)

        target_sl: Optional[float] = None
        reason: Optional[str] = None

        # 1. Evaluate Dynamic Trailing Stop
        if profit >= settings.TRAILING_STOP_TRIGGER_USD:
            dist_offset = settings.TRAILING_STOP_DISTANCE_POINTS * point
            step_offset = settings.TRAILING_STOP_STEP_POINTS * point

            if side == "BUY":
                candidate_trail = round(current - dist_offset, digits)
                # Must be profitable and strictly higher than entry and current SL + step
                if candidate_trail > entry and candidate_trail < current:
                    if current_sl is None or candidate_trail >= (current_sl + step_offset):
                        target_sl = candidate_trail
                        reason = "TRAILING_STOP"
            elif side == "SELL":
                candidate_trail = round(current + dist_offset, digits)
                # Must be profitable and strictly lower than entry and current SL - step
                if candidate_trail < entry and candidate_trail > current:
                    if current_sl is None or candidate_trail <= (current_sl - step_offset):
                        target_sl = candidate_trail
                        reason = "TRAILING_STOP"

        # 2. Evaluate Break-Even Lock (if trailing condition not triggered or not reached)
        if target_sl is None and profit >= settings.BREAK_EVEN_TRIGGER_USD:
            be_offset = settings.BREAK_EVEN_OFFSET_POINTS * point

            if side == "BUY":
                be_sl = round(entry + be_offset, digits)
                if current_sl is None or current_sl < be_sl:
                    if be_sl < current:
                        target_sl = be_sl
                        reason = "BREAK_EVEN"
            elif side == "SELL":
                be_sl = round(entry - be_offset, digits)
                if current_sl is None or current_sl > be_sl:
                    if be_sl > current:
                        target_sl = be_sl
                        reason = "BREAK_EVEN"

        if target_sl is None or reason is None:
            return None

        # Format idempotency key tied to ticket and integer price level
        level_int = int(round(target_sl / point))
        idemp_key = f"modify-{pos.ticket}-{level_int}"

        order_data = OrderCreate(
            account_id=account_id,
            idempotency_key=idemp_key,
            symbol=pos.symbol,
            side=pos.side,
            order_type="MODIFY",
            requested_volume=float(pos.volume),
            stop_loss=target_sl,
            take_profit=current_tp,
            magic_number=pos.magic_number or settings.MT5_MAGIC_NUMBER,
            comment=f"MODIFY:{pos.ticket}"
        )

        order_model = await self.ord_repo.create_order(order_data, status="RISK_APPROVED")

        logger.info(
            f"[{reason}] Enqueued SL modification for position #{pos.ticket} ({pos.symbol} {side}): "
            f"New SL={target_sl:.5f} (Old SL={current_sl}), Profit=${profit:.2f}"
        )

        await self.audit_repo.log_action(AuditLogCreate(
            entity_type="ORDER",
            entity_id=order_model.id,
            action=f"SL_{reason}_ENQUEUED",
            actor="TRAILING_STOP_ENGINE",
            payload={
                "ticket": pos.ticket,
                "symbol": pos.symbol,
                "side": side,
                "old_sl": current_sl,
                "new_sl": target_sl,
                "entry": entry,
                "current": current,
                "profit": profit,
                "reason": reason
            }
        ))

        return {
            "order_id": order_model.id,
            "ticket": pos.ticket,
            "symbol": pos.symbol,
            "reason": reason,
            "new_sl": target_sl,
            "old_sl": current_sl,
            "profit": profit
        }
