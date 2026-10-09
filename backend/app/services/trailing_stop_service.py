from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
import uuid
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import logger
from app.core.redis import get_cached_value, set_cached_value
from app.db.repositories.order_repository import OrderRepository
from app.db.repositories.position_repository import PositionRepository
from app.db.repositories.account_repository import AccountRepository
from app.db.repositories.audit_repository import AuditRepository
from app.models.position import PositionSyncItem
from app.models.order import OrderCreate
from app.models.risk import AuditLogCreate, SymbolSpec


class TrailingStopService:
    """
    Evaluates open positions for automated Break-Even locking and dynamic Trailing Stop.
    Features:
    - Multi-tier adaptive triggers: R-Multiple, Volatility (ATR), and Static/USD fallback.
    - Real-Time Risk Health Modulator: Adapts BE/Trailing aggression dynamically based on
      account drawdown stress level, consecutive loss streaks, and emergency kill-switches.
    - Broker stoplevel & spread freeze protection (failsafe rejection guard).
    - Monotonic SL ratcheting (preventing adverse SL degradation).
    - Strict idempotency keying and audit logging.
    """
    def __init__(self, session: AsyncSession):
        self.session = session
        self.ord_repo = OrderRepository(session)
        self.pos_repo = PositionRepository(session)
        self.acc_repo = AccountRepository(session)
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

    async def get_account_risk_state(self, account_id: str) -> Dict[str, Any]:
        """
        Evaluates real-time account risk health to dynamically modulate BE and Trailing parameters.
        Returns:
            stress_level: NORMAL | CAUTION | DEFENSIVE | EMERGENCY
            be_multiplier: Scaling factor for BE trigger (lower = locks earlier)
            trail_dist_multiplier: Scaling factor for trailing distance (lower = tighter protection)
        """
        state: Dict[str, Any] = {
            "stress_level": "NORMAL",
            "dd_pct": 0.0,
            "stress_ratio": 0.0,
            "emergency_stop": bool(settings.RISK_EMERGENCY_STOP),
            "be_multiplier": 1.0,
            "trail_dist_multiplier": 1.0,
        }

        # 1. Emergency Kill-Switch override
        if settings.RISK_EMERGENCY_STOP:
            state["stress_level"] = "EMERGENCY"
            state["be_multiplier"] = 0.0  # Instant BE on any positive gain
            state["trail_dist_multiplier"] = 0.5  # Tightly hug price at min safe buffer
            return state

        # 2. Account Balance vs Equity evaluation
        account = await self.acc_repo.get_by_account_id(account_id)
        if not account:
            return state

        balance = float(account.balance)
        equity = float(account.equity)
        if balance > 0:
            drawdown = max(0.0, balance - equity)
            dd_pct = drawdown / balance
            max_daily = max(0.001, settings.RISK_MAX_DAILY_LOSS_PCT)
            stress_ratio = dd_pct / max_daily

            state["dd_pct"] = round(dd_pct, 4)
            state["stress_ratio"] = round(stress_ratio, 4)

            # High stress: Drawdown consumed >= 70% of permissible daily loss
            if stress_ratio >= 0.70:
                state["stress_level"] = "DEFENSIVE"
                state["be_multiplier"] = 0.50  # Halve the BE trigger (locks 50% sooner)
                state["trail_dist_multiplier"] = 0.60  # Tighten trailing distance by 40%
            # Moderate stress: Drawdown consumed >= 35% of permissible daily loss
            elif stress_ratio >= 0.35:
                state["stress_level"] = "CAUTION"
                state["be_multiplier"] = 0.75  # Trigger BE 25% earlier
                state["trail_dist_multiplier"] = 0.80  # Tighten trailing distance by 20%
            else:
                state["stress_level"] = "NORMAL"
                state["be_multiplier"] = 1.0
                state["trail_dist_multiplier"] = 1.0

        return state

    async def get_or_record_initial_sl(self, pos: PositionSyncItem) -> Optional[float]:
        """
        Determines and caches the immutable initial stop loss for R-multiple calculations.
        """
        if pos.initial_stop_loss is not None and pos.initial_stop_loss > 0:
            await set_cached_value(f"position:{pos.ticket}:initial_sl", str(pos.initial_stop_loss), ttl_seconds=604800)
            return float(pos.initial_stop_loss)

        cached = await get_cached_value(f"position:{pos.ticket}:initial_sl")
        if cached:
            try:
                val = float(cached)
                if val > 0:
                    return val
            except (ValueError, TypeError):
                pass

        db_pos = await self.pos_repo.get_by_ticket(pos.ticket)
        if db_pos and db_pos.initial_stop_loss is not None and float(db_pos.initial_stop_loss) > 0:
            init_sl = float(db_pos.initial_stop_loss)
            await set_cached_value(f"position:{pos.ticket}:initial_sl", str(init_sl), ttl_seconds=604800)
            return init_sl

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

        # Evaluate account risk health once per sync batch
        risk_state = await self.get_account_risk_state(account_id)
        enqueued_actions: List[Dict[str, Any]] = []

        for pos in positions:
            action = await self.evaluate_position(account_id, pos, risk_state=risk_state)
            if action:
                enqueued_actions.append(action)

        if enqueued_actions:
            await self.session.commit()

        return enqueued_actions

    async def evaluate_position(
        self,
        account_id: str,
        pos: PositionSyncItem,
        risk_state: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        # Guard: Check if a modify command is already pending in the pipeline for this ticket
        has_pending = await self.ord_repo.has_pending_modify_for_ticket(account_id, pos.ticket)
        if has_pending:
            return None

        # Fetch live risk state if not passed from batch
        if risk_state is None:
            risk_state = await self.get_account_risk_state(account_id)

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

        # Apply Dynamic Risk Health Modulations
        be_multiplier = risk_state.get("be_multiplier", 1.0)
        trail_dist_multiplier = risk_state.get("trail_dist_multiplier", 1.0)
        stress_level = risk_state.get("stress_level", "NORMAL")

        effective_be_r = settings.BREAK_EVEN_TRIGGER_R * be_multiplier
        effective_be_usd = settings.BREAK_EVEN_TRIGGER_USD * be_multiplier
        effective_trail_r = max(settings.TRAILING_STOP_TRIGGER_R * trail_dist_multiplier, effective_be_r)
        effective_trail_usd = max(settings.TRAILING_STOP_TRIGGER_USD * trail_dist_multiplier, effective_be_usd)

        target_sl: Optional[float] = None
        reason: Optional[str] = None
        trigger_metric: Optional[str] = None

        # ---------------------------------------------------------
        # 1. EVALUATE DYNAMIC TRAILING STOP
        # ---------------------------------------------------------
        trailing_triggered = False
        trail_dist: float = 0.0

        if r_multiple is not None and r_multiple >= effective_trail_r:
            trailing_triggered = True
            trigger_metric = f"{r_multiple:.2f}R (eff. {effective_trail_r:.2f}R)"
            if settings.TRAILING_STOP_MODE in ("ATR", "DYNAMIC_HYBRID") and atr is not None and atr > 0:
                raw_dist = atr * settings.TRAILING_STOP_ATR_MULTIPLIER
            else:
                initial_risk_dist = abs(entry - initial_sl)
                raw_dist = settings.TRAILING_STOP_DISTANCE_R * initial_risk_dist
            trail_dist = max(raw_dist * trail_dist_multiplier, min_safe_dist)
        elif profit >= effective_trail_usd:
            trailing_triggered = True
            trigger_metric = f"${profit:.2f} (eff. ${effective_trail_usd:.2f})"
            if settings.TRAILING_STOP_MODE in ("ATR", "DYNAMIC_HYBRID") and atr is not None and atr > 0:
                raw_dist = atr * settings.TRAILING_STOP_ATR_MULTIPLIER
            else:
                raw_dist = settings.TRAILING_STOP_DISTANCE_POINTS * point
            trail_dist = max(raw_dist * trail_dist_multiplier, min_safe_dist)

        if trailing_triggered and trail_dist > 0:
            if side == "BUY":
                candidate_trail = round(current - trail_dist, digits)
                if candidate_trail > entry and (current - candidate_trail) >= min_safe_dist:
                    if current_sl is None or candidate_trail >= (current_sl + step_offset):
                        target_sl = candidate_trail
                        reason = "TRAILING_STOP"
            elif side == "SELL":
                candidate_trail = round(current + trail_dist, digits)
                if candidate_trail < entry and (candidate_trail - current) >= min_safe_dist:
                    if current_sl is None or candidate_trail <= (current_sl - step_offset):
                        target_sl = candidate_trail
                        reason = "TRAILING_STOP"

        # ---------------------------------------------------------
        # 2. EVALUATE BREAK-EVEN LOCK (If trailing not yet active)
        # ---------------------------------------------------------
        if target_sl is None:
            be_triggered = False

            if stress_level == "EMERGENCY":
                # Emergency Mode: Instant lock to BE on ANY positive price progression
                if (side == "BUY" and current > entry) or (side == "SELL" and current < entry):
                    be_triggered = True
                    trigger_metric = "EMERGENCY_LOCK"
            elif r_multiple is not None and r_multiple >= effective_be_r:
                be_triggered = True
                trigger_metric = f"{r_multiple:.2f}R (eff. {effective_be_r:.2f}R)"
            elif profit >= effective_be_usd:
                be_triggered = True
                trigger_metric = f"${profit:.2f} (eff. ${effective_be_usd:.2f})"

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
            f"[{reason}|{stress_level}] Enqueued SL modification for #{pos.ticket} ({pos.symbol} {side}): "
            f"SL={target_sl:.5f} (Old={current_sl}), Metric={trigger_metric}, Stress={stress_level}"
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
                "risk_profile": settings.RISK_PROFILE,
                "stress_level": stress_level,
                "stress_ratio": risk_state.get("stress_ratio", 0.0),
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
            "initial_sl": initial_sl,
            "stress_level": stress_level,
            "stress_ratio": risk_state.get("stress_ratio", 0.0)
        }
