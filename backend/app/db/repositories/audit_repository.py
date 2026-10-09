from typing import Any, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.db.models import AuditLogModel, RiskEventModel, SystemEventModel
from app.models.risk import RiskEventCreate, AuditLogCreate


class AuditRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def log_action(self, data: AuditLogCreate) -> AuditLogModel:
        entry = AuditLogModel(
            entity_type=data.entity_type,
            entity_id=data.entity_id,
            action=data.action,
            actor=data.actor,
            payload=data.payload or {}
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def log_risk_event(self, data: RiskEventCreate) -> RiskEventModel:
        entry = RiskEventModel(
            rule_name=data.rule_name,
            severity=data.severity,
            description=data.description,
            context=data.context or {}
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def log_system_event(self, event_type: str, description: str, context: dict[str, Any] | None = None) -> SystemEventModel:
        entry = SystemEventModel(
            event_type=event_type,
            description=description,
            context=context or {}
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def get_recent_audit_logs(self, limit: int = 50) -> List[AuditLogModel]:
        stmt = select(AuditLogModel).order_by(desc(AuditLogModel.created_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_recent_risk_events(self, limit: int = 50) -> List[RiskEventModel]:
        stmt = select(RiskEventModel).order_by(desc(RiskEventModel.created_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
