import pytest
import pandas as pd
from app.db.database import AsyncSessionLocal, init_db
from app.db.repositories.account_repository import AccountRepository
from app.db.repositories.position_repository import PositionRepository
from app.models.account import AccountCreate
from app.models.signal import SignalCreate
from app.models.risk import SymbolSpec
from app.models.position import PositionSyncItem
from app.services.order_service import OrderService
from app.services.position_service import PositionService
from app.services.signal_service import SignalService
from app.strategies.example_strategy import TrendEmaAtrStrategy


@pytest.fixture(autouse=True)
async def setup_database():
    await init_db()


@pytest.mark.asyncio
async def test_order_service_process_signal_success_and_rejection():
    async with AsyncSessionLocal() as session:
        acc_repo = AccountRepository(session)
        await acc_repo.upsert(AccountCreate(
            account_id="ACC_SVC_01",
            broker="MetaQuotes-Demo",
            server="DemoServer",
            currency="USD",
            leverage=100,
            balance=10000.0,
            equity=10000.0,
            margin=0.0,
            free_margin=10000.0,
            floating_profit=0.0
        ))
        await session.commit()

        order_svc = OrderService(session)
        spec = SymbolSpec(name="XAUUSD", tick_size=0.01, tick_value=1.0, min_lot=0.01, max_lot=50.0, lot_step=0.01)

        # 1. Valid Signal -> Order created
        valid_signal = SignalCreate(
            strategy_name="EMA_CROSS_V1",
            symbol="XAUUSD",
            direction="BUY",
            entry_price=2660.0,
            stop_loss=2650.0,
            take_profit=2680.0,
            confidence=0.85
        )
        order, risk_res = await order_svc.process_signal_to_order(
            signal=valid_signal,
            account_id="ACC_SVC_01",
            spec=spec,
            spread_points=10.0
        )
        assert order is not None
        assert order.status == "RISK_APPROVED"
        assert float(order.requested_volume) == 0.10
        assert risk_res.is_approved is True

        # 2. Invalid Signal (spread too high) -> Order rejected
        bad_spread_order, bad_risk = await order_svc.process_signal_to_order(
            signal=valid_signal,
            account_id="ACC_SVC_01",
            spec=spec,
            spread_points=50.0  # limit is 35
        )
        assert bad_spread_order is None
        assert bad_risk.is_approved is False


@pytest.mark.asyncio
async def test_position_reconciliation_service():
    async with AsyncSessionLocal() as session:
        pos_repo = PositionRepository(session)
        acc_repo = AccountRepository(session)
        await acc_repo.upsert(AccountCreate(
            account_id="ACC_RECON_01",
            broker="MetaQuotes-Demo",
            server="DemoServer",
            balance=5000.0,
            equity=5000.0,
            margin=0.0,
            free_margin=5000.0,
            floating_profit=0.0
        ))
        # Seed internal DB position
        await pos_repo.upsert_synced_position("ACC_RECON_01", PositionSyncItem(
            ticket=555111,
            symbol="EURUSD",
            side="BUY",
            volume=0.50,
            open_price=1.0800,
            current_price=1.0820,
            profit=100.0
        ))
        await session.commit()

        pos_svc = PositionService(session)

        # Case A: Perfect match snapshot
        match_res = await pos_svc.reconcile_positions("ACC_RECON_01", [
            PositionSyncItem(
                ticket=555111,
                symbol="EURUSD",
                side="BUY",
                volume=0.50,
                open_price=1.0800,
                current_price=1.0820,
                profit=100.0
            )
        ])
        assert match_res["status"] == "MATCH"
        assert len(match_res["discrepancies"]) == 0

        # Case B: Discrepancy (MT5 has an unrecorded ticket 999222)
        disc_res = await pos_svc.reconcile_positions("ACC_RECON_01", [
            PositionSyncItem(
                ticket=555111,
                symbol="EURUSD",
                side="BUY",
                volume=0.50,
                open_price=1.0800,
                current_price=1.0820,
                profit=100.0
            ),
            PositionSyncItem(
                ticket=999222,
                symbol="GBPUSD",
                side="SELL",
                volume=0.20,
                open_price=1.2700,
                current_price=1.2690,
                profit=20.0
            )
        ])
        assert disc_res["status"] == "DISCREPANCY_DETECTED"
        assert any("999222" in d for d in disc_res["discrepancies"])


@pytest.mark.asyncio
async def test_signal_service_end_to_end_flow():
    async with AsyncSessionLocal() as session:
        acc_repo = AccountRepository(session)
        await acc_repo.upsert(AccountCreate(
            account_id="ACC_SIG_E2E",
            broker="Demo",
            server="Demo",
            balance=10000.0,
            equity=10000.0,
            margin=0.0,
            free_margin=10000.0,
            floating_profit=0.0
        ))
        await session.commit()

        sig_svc = SignalService(session)
        strategy = TrendEmaAtrStrategy(fast_ema=3, slow_ema=7, atr_period=5)

        prices = [100.0] * 20 + [95.0] + [110.0]
        dates = pd.date_range("2026-01-01", periods=len(prices), freq="15min")
        df = pd.DataFrame({
            "open": prices,
            "high": [p + 1.0 for p in prices],
            "low": [p - 1.0 for p in prices],
            "close": prices,
            "volume": [100] * len(prices)
        }, index=dates)

        spec = SymbolSpec(name="XAUUSD", tick_size=0.01, tick_value=1.0, min_lot=0.01, max_lot=50.0, lot_step=0.01)

        result = await sig_svc.evaluate_strategy_and_order(
            strategy=strategy,
            symbol="XAUUSD",
            df=df,
            account_id="ACC_SIG_E2E",
            spec=spec
        )

        assert result["status"] == "ORDER_CREATED"
        assert result["order_id"] is not None
        assert result["signal_id"] is not None
