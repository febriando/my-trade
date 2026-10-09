import pytest
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app.db.database import Base
from app.db.models import PositionModel, OrderModel
from app.models.position import PositionSyncItem
from app.services.trailing_stop_service import TrailingStopService
from app.core.config import settings


@pytest.fixture
async def async_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async_session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with async_session_factory() as session:
        yield session

    await engine.dispose()


@pytest.mark.asyncio
async def test_trailing_stop_break_even_buy(async_session: AsyncSession):
    svc = TrailingStopService(async_session)

    pos = PositionSyncItem(
        ticket=1001,
        symbol="XAUUSD",
        side="BUY",
        volume=0.01,
        open_price=4180.00,
        current_price=4181.50,
        stop_loss=4175.00,
        take_profit=4190.00,
        profit=1.50, # Meets BREAK_EVEN_TRIGGER_USD ($1.00)
        magic_number=202601
    )

    action = await svc.evaluate_position("TEST_ACC", pos)
    assert action is not None
    assert action["reason"] == "BREAK_EVEN"
    assert action["ticket"] == 1001
    # Entry 4180.00 + 5 points * 0.01 = 4180.05
    assert action["new_sl"] == 4180.05

    # Check order was created in DB
    ord_model = await svc.ord_repo.get_by_id(action["order_id"])
    assert ord_model is not None
    assert ord_model.status == "RISK_APPROVED"
    assert ord_model.comment == "MODIFY:1001"
    assert float(ord_model.stop_loss) == 4180.05


@pytest.mark.asyncio
async def test_trailing_stop_break_even_sell(async_session: AsyncSession):
    svc = TrailingStopService(async_session)

    pos = PositionSyncItem(
        ticket=1002,
        symbol="XAUUSD",
        side="SELL",
        volume=0.01,
        open_price=4180.00,
        current_price=4178.50,
        stop_loss=4185.00,
        take_profit=4170.00,
        profit=1.50,
        magic_number=202601
    )

    action = await svc.evaluate_position("TEST_ACC", pos)
    assert action is not None
    assert action["reason"] == "BREAK_EVEN"
    assert action["ticket"] == 1002
    # Entry 4180.00 - 5 points * 0.01 = 4179.95
    assert action["new_sl"] == 4179.95


@pytest.mark.asyncio
async def test_trailing_stop_dynamic_ratchet_buy(async_session: AsyncSession):
    svc = TrailingStopService(async_session)

    pos = PositionSyncItem(
        ticket=1003,
        symbol="XAUUSD",
        side="BUY",
        volume=0.01,
        open_price=4180.00,
        current_price=4185.00,
        stop_loss=4180.05, # Already in BE
        take_profit=4195.00,
        profit=5.00, # Meets TRAILING_STOP_TRIGGER_USD ($2.00)
        magic_number=202601
    )

    action = await svc.evaluate_position("TEST_ACC", pos)
    assert action is not None
    assert action["reason"] == "TRAILING_STOP"
    # Current 4185.00 - 100 points * 0.01 = 4184.00
    assert action["new_sl"] == 4184.00
    assert action["new_sl"] > pos.open_price


@pytest.mark.asyncio
async def test_trailing_stop_skips_when_pending_exists(async_session: AsyncSession):
    svc = TrailingStopService(async_session)

    pos = PositionSyncItem(
        ticket=1004,
        symbol="XAUUSD",
        side="BUY",
        volume=0.01,
        open_price=4180.00,
        current_price=4182.00,
        stop_loss=4175.00,
        take_profit=4190.00,
        profit=2.00,
        magic_number=202601
    )

    # First run: should enqueue
    action1 = await svc.evaluate_position("TEST_ACC", pos)
    assert action1 is not None

    # Second immediate run without MT5 fill: should be skipped by guard
    action2 = await svc.evaluate_position("TEST_ACC", pos)
    assert action2 is None


@pytest.mark.asyncio
async def test_trailing_stop_skips_when_below_trigger(async_session: AsyncSession):
    svc = TrailingStopService(async_session)

    pos = PositionSyncItem(
        ticket=1005,
        symbol="XAUUSD",
        side="BUY",
        volume=0.01,
        open_price=4180.00,
        current_price=4180.50,
        stop_loss=4175.00,
        take_profit=4190.00,
        profit=0.50, # Below $1.00 BE trigger
        magic_number=202601
    )

    action = await svc.evaluate_position("TEST_ACC", pos)
    assert action is None
