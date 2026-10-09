from typing import List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.logging import logger
from app.db.models import PositionModel
from app.db.repositories.position_repository import PositionRepository
from app.db.repositories.account_repository import AccountRepository
from app.db.repositories.audit_repository import AuditRepository
from app.models.position import PositionSyncItem
from app.models.risk import AuditLogCreate, RiskEventCreate


class PositionService:
    """
    Manages portfolio position reconciliation and exposure calculation.
    """
    def __init__(self, session: AsyncSession):
        self.session = session
        self.pos_repo = PositionRepository(session)
        self.acc_repo = AccountRepository(session)
        self.audit_repo = AuditRepository(session)

    async def reconcile_positions(
        self,
        account_id: str,
        incoming_snapshot: List[PositionSyncItem]
    ) -> Dict[str, Any]:
        """
        Reconcile internal DB positions against MT5 terminal snapshot.
        If discrepancy is detected: logs RECONCILIATION_ALERT without unsafe auto-mutation.
        """
        db_positions = await self.pos_repo.get_open_positions(account_id)
        db_ticket_map = {p.ticket: p for p in db_positions}
        mt5_ticket_map = {p.ticket: p for p in incoming_snapshot}

        discrepancies: List[str] = []

        # 1. Check for untracked positions in MT5 (present in MT5, absent in DB)
        for ticket, mt5_pos in mt5_ticket_map.items():
            if ticket not in db_ticket_map:
                disc = f"MT5 position #{ticket} ({mt5_pos.symbol} {mt5_pos.volume} lots) not tracked in local DB."
                discrepancies.append(disc)

        # 2. Check for missing positions in MT5 (open in DB, missing in MT5 without fill record)
        for ticket, db_pos in db_ticket_map.items():
            if ticket not in mt5_ticket_map:
                disc = f"DB open position #{ticket} ({db_pos.symbol} {db_pos.volume} lots) missing from MT5 snapshot."
                discrepancies.append(disc)

        status = "MATCH" if len(discrepancies) == 0 else "DISCREPANCY_DETECTED"

        if len(discrepancies) > 0:
            logger.error(f"RECONCILIATION ALERT for account {account_id}: {discrepancies}")
            await self.audit_repo.log_risk_event(RiskEventCreate(
                rule_name="POSITION_RECONCILIATION",
                severity="CRITICAL",
                description="; ".join(discrepancies),
                context={"account_id": account_id, "discrepancies": discrepancies}
            ))
            await self.session.commit()

        return {
            "status": status,
            "db_positions_count": len(db_positions),
            "mt5_positions_count": len(incoming_snapshot),
            "discrepancies": discrepancies
        }

    async def get_portfolio_summary(self, account_id: str) -> Dict[str, Any]:
        account = await self.acc_repo.get_by_account_id(account_id)
        open_positions = await self.pos_repo.get_open_positions(account_id)

        symbol_exposure: Dict[str, float] = {}
        total_volume = 0.0
        total_floating_profit = 0.0

        for p in open_positions:
            vol = float(p.volume)
            total_volume += vol
            total_floating_profit += float(p.profit)
            symbol_exposure[p.symbol] = round(symbol_exposure.get(p.symbol, 0.0) + vol, 4)

        balance = float(account.balance) if account else 0.0
        equity = float(account.equity) if account else 0.0
        margin = float(account.margin) if account else 0.0
        free_margin = float(account.free_margin) if account else 0.0

        return {
            "account_id": account_id,
            "balance": balance,
            "equity": equity,
            "margin": margin,
            "free_margin": free_margin,
            "floating_profit": total_floating_profit,
            "open_positions_count": len(open_positions),
            "total_exposure_lots": round(total_volume, 4),
            "symbol_exposure": symbol_exposure
        }
