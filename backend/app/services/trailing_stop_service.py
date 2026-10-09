from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
import uuid
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import logger
from app.core.redis import get_cached_value, set_cached_value
from app.db.repositories.order_repository import OrderRepository
from app.db.repositories.position_repository import PositionRepository
from app.db.repositories.audit_repository import AuditRepository
from app.models.position import PositionSyncItem
from app.models.order import OrderCreate
from app.models.risk import AuditLogCreate, SymbolSpec


class TrailingStopService:
    """
    Evaluates open positions for automated Break-Even locking and dynamic Trailing Stop.
    Features:
    - Multi-tier adaptive triggers: R-Multiple, Volatility (ATR), and Static/USD fallback.
    - Broker stoplevel & spread freeze protection (failsafe rejection guard).
    - Monotonic SL ratcheting (preventing adverse SL degradation).
    - Strict idempotency keying and audit logging.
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
                lot_step=0.01,
                stops_level=10,
                spread_points=15.0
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
                lot_step=0.01,
                stops_level=10,
                spread_points=12.0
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
                lot_step=0.01,
                stops_level=10,
                spread_points=10.0
            )

    async def get_cached_atr(self, symbol: str) -> Optional[float]:
        """
        Retrieves cached ATR value from Redis for volatility-based scaling.
        """
        for key in (f"market:{symbol}:atr", f"market:{symbol}:atr_14"):
            cached = await get_cached_value(key)
            if cached:
                try:
                    val = float(cached)
                    if val > 0:
                        return val
                except (ValueError, TypeError):
                    pass
        return None

    async def get_or_record_initial_sl(self, pos: PositionSyncItem) -> Optional[float]:
        """
        Determines and caches the immutable initial stop loss for R-multiple calculations.
        """
        # 1. Direct model attribute if populated
        if pos.initial_stop_loss is not None and pos.initial_stop_loss > 0:
            await set_cached_value(f"position:{pos.ticket}:initial_sl", str(pos.initial_stop_loss), ttl_seconds=604800)
            return float(pos.initial_stop_loss)

        # 2. Redis cache
        cached = await get_cached_value(f"position:{pos.ticket}:initial_sl")
        if cached:
            try:
                val = float(cached)
                if val > 0:
                    return val
            except (ValueError, TypeError):
                pass

        # 3. Database lookup for recorded initial SL
        db_pos = await self.pos_repo.get_by_ticket(pos.ticket)
        if db_pos and db_pos.initial_stop_loss is not None and float(db_pos.initial_stop_loss) > 0:
            init_sl = float(db_pos.initial_stop_loss)
            await set_cached_value(f"position:{pos.ticket}:initial_sl", str(init_sl), ttl_seconds=604800)
            return init_sl

        # 4. Check if current pos.stop_loss is on the loss side of entry (unmodified initial SL)
        if pos.stop_loss is not None and pos.stop_loss > 0:
            curr_sl = float(pos.stop_loss)
            entry = float(pos.open_price)
            side = pos.side.upper()
            if (side == "BUY" and curr_sl < entry) or (side == "SELL" and curr_sl > entry):
                await set_cached_value(f"position:{pos.ticket}:initial_sl", str(curr_sl), ttl_seconds=604800)
                return curr_sl

        return None

    @staticmethod
    def calculate_risk_multiple(
        entry: float,
        current: float,
        side: str,
        initial_sl: Optional[float]
    ) -> Optional[float]:
        """
        Calculates floating profit as a multiple of initial risk (R).
        """
        if initial_sl is None or initial_sl <= 0:
            return None

        if side == "BUY":
            risk_dist = entry - initial_sl
            if risk_dist <= 0:
                return None
            profit_dist = current - entry
            return round(profit_dist / risk_dist, 4)
        elif side == "SELL":
            risk_dist = initial_sl - entry
            if risk_dist <= 0:
                return None
            profit_dist = entry - current
            return round(profit_dist / risk_dist, 4)

        return None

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

        # Minimum broker freeze/stoplevel safety distance in price units
        min_safe_points = max(float(spec.stops_level), float(spec.spread_points), float(settings.TRAILING_STOP_MIN_DISTANCE_POINTS))
        min_safe_dist = min_safe_points * point
        step_offset = settings.TRAILING_STOP_STEP_POINTS * point

        # Dynamic risk and volatility metrics
        initial_sl = await self.get_or_record_initial_sl(pos)
        r_multiple = self.calculate_risk_multiple(entry, current, side, initial_sl)
        atr = await self.get_cached_atr(pos.symbol)

        target_sl: Optional[float] = None
        reason: Optional[str] = None
        trigger_metric: Optional[str] = None

        # ---------------------------------------------------------
        # 1. EVALUATE DYNAMIC TRAILING STOP
        # ---------------------------------------------------------
        trailing_triggered = False
        trail_dist: float = 0.0

        if r_multiple is not None and r_multiple >= settings.TRAILING_STOP_TRIGGER_R:
            trailing_triggered = True
            trigger_metric = f"{r_multiple:.2f}R"
            if settings.TRAILING_STOP_MODE in ("ATR", "DYNAMIC_HYBRID") and atr is not None and atr > 0:
                trail_dist = max(atr * settings.TRAILING_STOP_ATR_MULTIPLIER, min_safe_dist)
            else:
                initial_risk_dist = abs(entry - initial_sl)
                trail_dist = max(settings.TRAILING_STOP_DISTANCE_R * initial_risk_dist, min_safe_dist)
        elif profit >= settings.TRAILING_STOP_TRIGGER_USD:
            trailing_triggered = True
            trigger_metric = f"${profit:.2f}"
            if settings.TRAILING_STOP_MODE in ("ATR", "DYNAMIC_HYBRID") and atr is not None and atr > 0:
                trail_dist = max(atr * settings.TRAILING_STOP_ATR_MULTIPLIER, min_safe_dist)
            else:
                trail_dist = max(settings.TRAILING_STOP_DISTANCE_POINTS * point, min_safe_dist)

        if trailing_triggered and trail_dist > 0:
            if side == "BUY":
                candidate_trail = round(current - trail_dist, digits)
                # Must be profitable, below current price, maintain stoplevel safety, and ratchet upwards
                if candidate_trail > entry and (current - candidate_trail) >= min_safe_dist:
                    if current_sl is None or candidate_trail >= (current_sl + step_offset):
                        target_sl = candidate_trail
                        reason = "TRAILING_STOP"
            elif side == "SELL":
                candidate_trail = round(current + trail_dist, digits)
                # Must be profitable, above current price, maintain stoplevel safety, and ratchet downwards
                if candidate_trail < entry and (candidate_trail - current) >= min_safe_dist:
                    if current_sl is None or candidate_trail <= (current_sl - step_offset):
                        target_sl = candidate_trail
                        reason = "TRAILING_STOP"

        # ---------------------------------------------------------
        # 2. EVALUATE BREAK-EVEN LOCK (If trailing not yet active)
        # ---------------------------------------------------------
        if target_sl is None:
            be_triggered = False
            if r_multiple is not None and r_multiple >= settings.BREAK_EVEN_TRIGGER_R:
                be_triggered = True
                trigger_metric = f"{r_multiple:.2f}R"
            elif profit >= settings.BREAK_EVEN_TRIGGER_USD:
                be_triggered = True
                trigger_metric = f"${profit:.2f}"

            if be_triggered:
                be_offset = settings.BREAK_EVEN_OFFSET_POINTS * point
                if side == "BUY":
                    be_sl = round(entry + be_offset, digits)
                    if current_sl is None or current_sl < be_sl:
                        if (current - be_sl) >= min_safe_dist:
                            target_sl = be_sl
                            reason = "BREAK_EVEN"
                elif side == "SELL":
                    be_sl = round(entry - be_offset, digits)
                    if current_sl is None or current_sl > be_sl:
                        if (be_sl - current) >= min_safe_dist:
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
            f"[{reason}] Enqueued SL modification for #{pos.ticket} ({pos.symbol} {side}): "
            f"SL={target_sl:.5f} (Old={current_sl}), Metric={trigger_metric}, R={r_multiple}"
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
                "initial_sl": initial_sl,
                "r_multiple": r_multiple,
                "trigger_metric": trigger_metric,
                "atr": atr,
                "min_safe_dist": min_safe_dist,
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
            "profit": profit,
            "r_multiple": r_multiple,
            "initial_sl": initial_sl
        }
