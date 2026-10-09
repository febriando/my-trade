import pytest
from datetime import datetime, timezone
from app.db.database import AsyncSessionLocal, init_db
from app.db.repositories.account_repository import AccountRepository
from app.db.repositories.signal_repository import SignalRepository
from app.db.repositories.order_repository import OrderRepository
from app.db.repositories.position_repository import PositionRepository
from app.db.repositories.audit_repository import AuditRepository
from app.models.account import AccountCreate
from app.models.signal import SignalCreate
from app.models.order import OrderCreate
from app.models.position import PositionSyncItem
from app.models.risk import RiskEventCreate, AuditLogCreate


@pytest.fixture(autouse=True)
async def setup_database():
    await init_db()


@pytest.mark.asyncio
async def test_account_repository_upsert_and_fetch():
    async with AsyncSessionLocal() as session:
        repo = AccountRepository(session)
        acc_data = AccountCreate(
            account_id="ACC_1001",
            broker="MetaQuotes-Demo",
            server="MetaQuotes-Demo",
            currency="USD",
            leverage=100,
            balance=10000.0,
            equity=10050.0,
            margin=200.0,
            free_margin=9850.0,
            floating_profit=50.0
        )
        created = await repo.upsert(acc_data)
        await session.commit()
        assert created.account_id == "ACC_1001"
        assert float(created.balance) == 10000.0

        # Update existing
        acc_data.balance = 10500.0
        updated = await repo.upsert(acc_data)
        await session.commit()
        assert float(updated.balance) == 10500.0


@pytest.mark.asyncio
async def test_signal_and_order_lifecycle():
    async with AsyncSessionLocal() as session:
        sig_repo = SignalRepository(session)
        ord_repo = OrderRepository(session)

        # 1. Create Signal
        sig_in = SignalCreate(
            strategy_name="EMA_CROSS_V1",
            symbol="XAUUSD",
            direction="BUY",
            entry_price=2650.0,
            stop_loss=2640.0,
            take_profit=2670.0,
            confidence=0.9,
            timeframe="M15"
        )
        signal = await sig_repo.create_signal(sig_in)
        assert signal.id is not None
        assert signal.status == "PENDING"

        # 2. Create Order linked to signal
        import uuid
        test_key = f"ORD-TEST-{uuid.uuid4()}"
        ord_in = OrderCreate(
            signal_id=signal.id,
            account_id="ACC_1001",
            idempotency_key=test_key,
            symbol="XAUUSD",
            side="BUY",
            order_type="MARKET",
            requested_volume=0.10,
            stop_loss=2640.0,
            take_profit=2670.0,
            magic_number=202601,
            comment="EMA_CROSS_V1"
        )
        order = await ord_repo.create_order(ord_in, status="VALIDATED")
        await session.commit()
        assert order.id is not None
        assert order.status == "VALIDATED"

        # 3. Advance Lifecycle
        await ord_repo.update_status(order.id, status="RISK_APPROVED")
        pending = await ord_repo.get_pending_orders("ACC_1001")
        assert len(pending) == 1
        assert pending[0].id == order.id

        await ord_repo.update_status(order.id, status="FILLED", filled_volume=0.10)
        filled_order = await ord_repo.get_by_id(order.id)
        assert filled_order.status == "FILLED"
        assert float(filled_order.filled_volume) == 0.10


@pytest.mark.asyncio
async def test_position_sync_and_close():
    async with AsyncSessionLocal() as session:
        pos_repo = PositionRepository(session)
        import random
        test_ticket = random.randint(1000000, 9999999)
        sync_item = PositionSyncItem(
            ticket=test_ticket,
            symbol="XAUUSD",
            side="BUY",
            volume=0.10,
            open_price=2650.0,
            current_price=2655.0,
            stop_loss=2640.0,
            take_profit=2670.0,
            profit=50.0,
            magic_number=202601,
            open_time=datetime.now(timezone.utc)
        )
        pos = await pos_repo.upsert_synced_position("ACC_1001", sync_item)
        await session.commit()
        assert pos.ticket == test_ticket
        assert pos.is_closed is False

        open_positions = await pos_repo.get_open_positions("ACC_1001")
        assert len(open_positions) >= 1

        closed = await pos_repo.mark_closed(test_ticket)
        await session.commit()
        assert closed.is_closed is True
        assert closed.closed_at is not None


@pytest.mark.asyncio
async def test_audit_and_risk_event_logging():
    async with AsyncSessionLocal() as session:
        audit_repo = AuditRepository(session)
        
        # Log action
        audit = await audit_repo.log_action(AuditLogCreate(
            entity_type="ORDER",
            entity_id="ORD-TEST-001",
            action="SEND_DISPATCH",
            actor="SYSTEM",
            payload={"volume": 0.10}
        ))
        assert audit.id is not None

        # Log risk breach
        risk_event = await audit_repo.log_risk_event(RiskEventCreate(
            rule_name="MAX_DRAWDOWN",
            severity="WARNING",
            description="Daily drawdown reached 2.5%",
            context={"current_dd": 0.025, "limit": 0.03}
        ))
        await session.commit()
        assert risk_event.id is not None
        assert risk_event.severity == "WARNING"
