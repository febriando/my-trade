import math
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.logging import logger
from app.db.models import AccountModel, PositionModel
from app.db.repositories.account_repository import AccountRepository
from app.db.repositories.position_repository import PositionRepository
from app.db.repositories.audit_repository import AuditRepository
from app.models.risk import (
    SymbolSpec,
    RiskEvaluationRequest,
    RiskEvaluationResult,
    RiskEventCreate
)
from app.risk.position_sizing import PositionSizer
from app.risk.limits import RiskLimitChecker


class RiskManager:
    """
    Central Risk Management authority.
    Verifies all trades against risk budgets and broker constraints.
    Enforces a strict fail-closed pattern: any ambiguity or limit breach immediately rejects the trade.
    """
    def __init__(self, session: AsyncSession):
        self.session = session
        self.account_repo = AccountRepository(session)
        self.position_repo = PositionRepository(session)
        self.audit_repo = AuditRepository(session)

    async def evaluate_order(
        self,
        req: RiskEvaluationRequest,
        spec: SymbolSpec,
        daily_loss_amount: float = 0.0
    ) -> RiskEvaluationResult:
        rejections: List[str] = []

        # 1. Critical Emergency & Live Trading Gates
        em_err = RiskLimitChecker.check_emergency_stop()
        if em_err:
            rejections.append(em_err)

        live_err = RiskLimitChecker.check_live_trading_safeguard()
        if live_err:
            rejections.append(live_err)

        # 2. SL / TP Geometry Validation
        geom_err = RiskLimitChecker.validate_sl_tp(
            side=req.side,
            entry_price=req.entry_price,
            stop_loss=req.stop_loss,
            take_profit=req.take_profit
        )
        if geom_err:
            rejections.append(geom_err)

        # 3. Spread Check
        spread_err = RiskLimitChecker.check_spread(req.spread_points)
        if spread_err:
            rejections.append(spread_err)

        # 4. Fetch Account & Position States
        account = await self.account_repo.get_by_account_id(req.account_id)
        if not account:
            rejections.append(f"Account {req.account_id} not found in database.")
            return RiskEvaluationResult(
                is_approved=False,
                calculated_volume=0.0,
                rejection_reasons=rejections
            )

        equity = float(account.equity)
        if equity <= 0:
            rejections.append(f"Account equity is zero or negative ({equity:.2f}).")

        # 5. Daily Loss Check
        daily_err = RiskLimitChecker.check_daily_loss(account, daily_loss_amount)
        if daily_err:
            rejections.append(daily_err)

        # 6. Open Positions & Exposure Checks
        open_positions = await self.position_repo.get_open_positions(req.account_id)
        pos_err = RiskLimitChecker.check_open_positions_limit(open_positions)
        if pos_err:
            rejections.append(pos_err)

        current_sym_vol = sum(float(p.volume) for p in open_positions if p.symbol == req.symbol and not p.is_closed)
        current_tot_vol = sum(float(p.volume) for p in open_positions if not p.is_closed)
        rem_sym_exp = max(0.0, settings.RISK_MAX_EXPOSURE_PER_SYMBOL - current_sym_vol)
        rem_tot_exp = max(0.0, settings.RISK_MAX_TOTAL_EXPOSURE - current_tot_vol)
        max_allowed_vol = min(rem_sym_exp, rem_tot_exp)

        if max_allowed_vol <= 0:
            rejections.append(f"Maximum allowed exposure reached for {req.symbol} (current open: {current_sym_vol:.2f} lots, limit: {settings.RISK_MAX_EXPOSURE_PER_SYMBOL:.2f} lots).")

        # 7. Calculate Position Sizing
        lot_size, actual_risk = PositionSizer.calculate_lot_size(
            equity=equity,
            risk_pct=settings.RISK_MAX_RISK_PER_TRADE_PCT,
            entry_price=req.entry_price,
            stop_loss=req.stop_loss,
            spec=spec,
            max_allowed_volume=max_allowed_vol
        )

        # Margin pre-flight check: ensure required margin does not exceed available free margin
        free_margin = float(account.free_margin) if account.free_margin is not None else equity
        leverage = float(account.leverage) if (account.leverage and account.leverage > 0) else 100.0
        contract_size = float(spec.contract_size) if spec.contract_size > 0 else 100.0
        margin_per_lot = (contract_size * req.entry_price) / leverage

        if margin_per_lot > 0 and free_margin > 0 and lot_size > 0:
            max_margin_lots = (free_margin * 0.85) / margin_per_lot
            if lot_size > max_margin_lots:
                steps_margin = math.floor(max_margin_lots / spec.lot_step)
                lot_size = round(steps_margin * spec.lot_step, 4)
                actual_risk = lot_size * (abs(req.entry_price - req.stop_loss) / spec.tick_size) * spec.tick_value
                if lot_size < spec.min_lot:
                    rejections.append(f"Insufficient free margin: requires at least {spec.min_lot} lot (${margin_per_lot * spec.min_lot:.2f} margin), free margin: ${free_margin:.2f}.")

        if lot_size <= 0 and max_allowed_vol > 0 and not rejections:
            rejections.append("Calculated position size is 0.0 or below minimum permissible risk threshold.")

        # 8. Verify Sized Exposure Limits
        exp_sym_err = RiskLimitChecker.check_symbol_exposure(req.symbol, lot_size, open_positions)
        if exp_sym_err:
            rejections.append(exp_sym_err)

        exp_tot_err = RiskLimitChecker.check_total_exposure(lot_size, open_positions)
        if exp_tot_err:
            rejections.append(exp_tot_err)

        is_approved = (len(rejections) == 0)

        # Log breach if rejected
        if not is_approved:
            logger.warning(
                f"Risk rejection for account {req.account_id} on {req.symbol}: {rejections}",
                extra={"account_id": req.account_id, "symbol": req.symbol}
            )
            await self.audit_repo.log_risk_event(RiskEventCreate(
                rule_name="ORDER_EVALUATION",
                severity="BREACH",
                description="; ".join(rejections),
                context={
                    "account_id": req.account_id,
                    "symbol": req.symbol,
                    "rejections": rejections,
                    "equity": equity
                }
            ))

        return RiskEvaluationResult(
            is_approved=is_approved,
            calculated_volume=lot_size if is_approved else 0.0,
            rejection_reasons=rejections,
            risk_amount_currency=actual_risk if is_approved else 0.0,
            risk_pct_used=(actual_risk / equity) if equity > 0 and is_approved else 0.0,
            account_equity=equity
        )
