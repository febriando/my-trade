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
    from app.core.redis import _in_memory_cache
    _in_memory_cache.clear()

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async_session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with async_session_factory() as session:
        yield session

    await engine.dispose()
    _in_memory_cache.clear()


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


@pytest.mark.asyncio
async def test_trailing_stop_r_multiple_break_even(async_session: AsyncSession):
    svc = TrailingStopService(async_session)

    # Initial risk = 4180.00 - 4170.00 = 10.00 price points
    # Price moves to 4190.50 (+10.50 points => 1.05R >= 1.0R trigger)
    pos = PositionSyncItem(
        ticket=2001,
        symbol="XAUUSD",
        side="BUY",
        volume=0.01,
        open_price=4180.00,
        current_price=4190.50,
        stop_loss=4170.00,
        initial_stop_loss=4170.00,
        take_profit=4210.00,
        profit=0.10, # Very small profit in USD, but R >= 1.0R
        magic_number=202601
    )

    action = await svc.evaluate_position("TEST_ACC", pos)
    assert action is not None
    assert action["reason"] == "BREAK_EVEN"
    assert action["r_multiple"] >= 1.0
    # Entry 4180.00 + 5 points * 0.01 = 4180.05
    assert action["new_sl"] == 4180.05


@pytest.mark.asyncio
async def test_trailing_stop_r_multiple_dynamic_trailing(async_session: AsyncSession):
    svc = TrailingStopService(async_session)

    # Initial risk = 4180.00 - 4175.00 = 5.00
    # Current price = 4188.00 => profit dist = 8.00 => R = 1.6R (>= 1.5R trigger)
    # Distance = 1.0R * 5.00 = 5.00 => Candidate SL = 4188.00 - 5.00 = 4183.00
    pos = PositionSyncItem(
        ticket=2002,
        symbol="XAUUSD",
        side="BUY",
        volume=0.01,
        open_price=4180.00,
        current_price=4188.00,
        stop_loss=4180.05,
        initial_stop_loss=4175.00,
        take_profit=4200.00,
        profit=8.00,
        magic_number=202601
    )

    action = await svc.evaluate_position("TEST_ACC", pos)
    assert action is not None
    assert action["reason"] == "TRAILING_STOP"
    assert action["r_multiple"] == 1.6
    assert action["new_sl"] == 4183.00


@pytest.mark.asyncio
async def test_trailing_stop_atr_adaptive_trailing(async_session: AsyncSession):
    from app.core.redis import set_cached_value
    svc = TrailingStopService(async_session)

    # Set cached ATR in Redis
    await set_cached_value("market:XAUUSD:atr", "2.00")

    # Initial risk = 4180.00 - 4175.00 = 5.00
    # Current price = 4190.00 => R = 2.0R
    # ATR = 2.00, ATR multiplier = 2.0 => trail dist = 4.00
    # Candidate SL = 4190.00 - 4.00 = 4186.00
    pos = PositionSyncItem(
        ticket=2003,
        symbol="XAUUSD",
        side="BUY",
        volume=0.01,
        open_price=4180.00,
        current_price=4190.00,
        stop_loss=4180.05,
        initial_stop_loss=4175.00,
        take_profit=4200.00,
        profit=10.00,
        magic_number=202601
    )

    action = await svc.evaluate_position("TEST_ACC", pos)
    assert action is not None
    assert action["reason"] == "TRAILING_STOP"
    assert action["new_sl"] == 4186.00


@pytest.mark.asyncio
async def test_trailing_stop_stoplevel_safety_guard(async_session: AsyncSession):
    svc = TrailingStopService(async_session)

    # Candidate BE level would be 4180.05.
    # Current price is 4180.10.
    # Distance between current and BE is 0.05 (5 points).
    # Since min safe distance is at least 15 points (0.15), it must be rejected to prevent MT5 stoplevel error.
    pos = PositionSyncItem(
        ticket=2004,
        symbol="XAUUSD",
        side="BUY",
        volume=0.01,
        open_price=4180.00,
        current_price=4180.10,
        stop_loss=4175.00,
        initial_stop_loss=4175.00,
        take_profit=4190.00,
        profit=1.50,
        magic_number=202601
    )

    action = await svc.evaluate_position("TEST_ACC", pos)
    assert action is None


@pytest.mark.asyncio
async def test_trailing_stop_dynamic_ratchet_sell(async_session: AsyncSession):
    svc = TrailingStopService(async_session)

    # SELL: Entry 4180.00, Initial SL 4185.00 (Risk = 5.00)
    # Current price 4172.00 (Profit dist = 8.00 => R = 1.6R)
    # Trail dist = 1.0R * 5.00 = 5.00
    # Candidate SL = 4172.00 + 5.00 = 4177.00
    pos = PositionSyncItem(
        ticket=2005,
        symbol="XAUUSD",
        side="SELL",
        volume=0.01,
        open_price=4180.00,
        current_price=4172.00,
        stop_loss=4179.95, # Already in BE
        initial_stop_loss=4185.00,
        take_profit=4160.00,
        profit=8.00,
        magic_number=202601
    )

    action = await svc.evaluate_position("TEST_ACC", pos)
    assert action is not None
    assert action["reason"] == "TRAILING_STOP"
    assert action["new_sl"] == 4177.00
    assert action["new_sl"] < pos.open_price


@pytest.mark.asyncio
async def test_trailing_stop_risk_profile_modulation(async_session: AsyncSession):
    from app.risk.profiles import apply_risk_profile
    svc = TrailingStopService(async_session)

    # Position with 0.85R profit (between LOW 0.75R and NORMAL 1.0R)
    # Initial risk = 4180.00 - 4170.00 = 10.00 points
    # Current price = 4188.50 (+8.50 points => 0.85R)
    pos = PositionSyncItem(
        ticket=3001,
        symbol="XAUUSD",
        side="BUY",
        volume=0.01,
        open_price=4180.00,
        current_price=4188.50,
        stop_loss=4170.00,
        initial_stop_loss=4170.00,
        take_profit=4200.00,
        profit=0.05,
        magic_number=202601
    )

    # Under NORMAL profile (BE trigger = 1.0R): 0.85R should NOT trigger BE
    apply_risk_profile("NORMAL")
    action_normal = await svc.evaluate_position("TEST_ACC", pos)
    assert action_normal is None

    # Under LOW profile (BE trigger = 0.75R): 0.85R SHOULD trigger BE
    apply_risk_profile("LOW")
    action_low = await svc.evaluate_position("TEST_ACC", pos)
    assert action_low is not None
    assert action_low["reason"] == "BREAK_EVEN"

    # Reset back to NORMAL
    apply_risk_profile("NORMAL")


@pytest.mark.asyncio
async def test_trailing_stop_drawdown_defensive_modulation(async_session: AsyncSession):
    from app.risk.profiles import apply_risk_profile
    from app.models.account import AccountCreate
    apply_risk_profile("NORMAL")
    svc = TrailingStopService(async_session)

    # Create account with balance 10,000 and equity 9,760 (Drawdown = 2.4%, max daily = 3.0%)
    # Stress ratio = 0.024 / 0.030 = 0.80 (>= 0.70 => DEFENSIVE MODE)
    # In DEFENSIVE MODE: be_multiplier = 0.50 => effective BE trigger = 1.0R * 0.5 = 0.5R
    acc_repo = svc.acc_repo
    await acc_repo.upsert(AccountCreate(
        account_id="STRESSED_ACC",
        broker="TestBroker",
        server="TestServer",
        currency="USD",
        leverage=100,
        balance=10000.0,
        equity=9760.0,
        margin=100.0,
        free_margin=9660.0,
        floating_profit=-240.0
    ))

    # Position with 0.60R profit (below normal 1.0R, but above defensive 0.50R)
    # Initial risk = 4180.00 - 4170.00 = 10.00
    # Current price = 4186.00 (profit dist = 6.00 => 0.60R)
    pos = PositionSyncItem(
        ticket=3002,
        symbol="XAUUSD",
        side="BUY",
        volume=0.01,
        open_price=4180.00,
        current_price=4186.00,
        stop_loss=4170.00,
        initial_stop_loss=4170.00,
        take_profit=4200.00,
        profit=0.05,
        magic_number=202601
    )

    action = await svc.evaluate_position("STRESSED_ACC", pos)
    assert action is not None
    assert action["reason"] == "BREAK_EVEN"
    assert action["stress_level"] == "DEFENSIVE"
    assert action["stress_ratio"] >= 0.70


@pytest.mark.asyncio
async def test_trailing_stop_emergency_stop_instant_lock(async_session: AsyncSession):
    svc = TrailingStopService(async_session)

    # Engage emergency stop kill-switch
    settings.RISK_EMERGENCY_STOP = True

    try:
        # Position with tiny floating profit (0.15R)
        pos = PositionSyncItem(
            ticket=3003,
            symbol="XAUUSD",
            side="BUY",
            volume=0.01,
            open_price=4180.00,
            current_price=4181.50, # Price is comfortably above entry + safe distance
            stop_loss=4175.00,
            initial_stop_loss=4175.00,
            take_profit=4200.00,
            profit=0.10,
            magic_number=202601
        )

        action = await svc.evaluate_position("TEST_ACC", pos)
        assert action is not None
        assert action["reason"] == "BREAK_EVEN"
        assert action["stress_level"] == "EMERGENCY"
        assert action["new_sl"] == 4180.05
    finally:
        settings.RISK_EMERGENCY_STOP = False


