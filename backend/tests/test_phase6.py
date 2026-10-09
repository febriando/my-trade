import pytest
import pandas as pd
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.db.database import AsyncSessionLocal, init_db
from app.db.repositories.account_repository import AccountRepository
from app.models.account import AccountCreate
from app.models.risk import SymbolSpec
from app.strategies.example_strategy import TrendEmaAtrStrategy
from backtests.backtest_engine import BacktestEngine


@pytest.fixture(autouse=True)
async def setup_database():
    await init_db()


def test_backtest_engine_execution():
    spec = SymbolSpec(
        name="XAUUSD",
        point=0.01,
        digits=2,
        tick_size=0.01,
        tick_value=1.0,
        contract_size=100.0,
        min_lot=0.01,
        max_lot=50.0,
        lot_step=0.01
    )
    # Generate 100 bars of trending then oscillating data
    prices = [2600.0 + (i * 0.8 if i < 50 else (50 * 0.8) - ((i - 50) * 0.5)) for i in range(100)]
    dates = pd.date_range("2026-01-01", periods=len(prices), freq="15min")
    df = pd.DataFrame({
        "open": prices,
        "high": [p + 2.0 for p in prices],
        "low": [p - 2.0 for p in prices],
        "close": prices,
        "volume": [150] * len(prices)
    }, index=dates)

    train_df, val_df, test_df = BacktestEngine.train_val_test_split(df, 0.5, 0.25)
    assert len(train_df) == 50
    assert len(val_df) == 25
    assert len(test_df) == 25

    engine = BacktestEngine(symbol="XAUUSD", spec=spec, initial_balance=10000.0, risk_pct=0.01)
    strategy = TrendEmaAtrStrategy(fast_ema=3, slow_ema=7, atr_period=5)
    res = engine.run(strategy, df)

    assert "initial_balance" in res
    assert "final_balance" in res
    assert "win_rate_pct" in res
    assert "profit_factor" in res
    assert "max_drawdown" in res


@pytest.mark.asyncio
async def test_management_api_endpoints():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Pre-seed account
        async with AsyncSessionLocal() as session:
            repo = AccountRepository(session)
            await repo.upsert(AccountCreate(
                account_id="ACC_MGMT_01",
                broker="MetaQuotes-Demo",
                server="DemoServer",
                balance=15000.0,
                equity=15200.0,
                margin=300.0,
                free_margin=14900.0,
                floating_profit=200.0
            ))
            await session.commit()

        # 1. /api/v1/account
        acc_res = await client.get("/api/v1/account?account_id=ACC_MGMT_01")
        assert acc_res.status_code == 200
        acc_data = acc_res.json()
        assert acc_data["balance"] == 15000.0
        assert acc_data["equity"] == 15200.0

        # 2. /api/v1/positions
        pos_res = await client.get("/api/v1/positions?account_id=ACC_MGMT_01")
        assert pos_res.status_code == 200
        assert isinstance(pos_res.json(), list)

        # 3. /api/v1/orders
        ord_res = await client.get("/api/v1/orders")
        assert ord_res.status_code == 200
        assert isinstance(ord_res.json(), list)

        # 4. /api/v1/signals
        sig_res = await client.get("/api/v1/signals")
        assert sig_res.status_code == 200
        assert isinstance(sig_res.json(), list)

        # 5. /api/v1/risk and emergency stop toggle
        risk_res = await client.get("/api/v1/risk")
        assert risk_res.status_code == 200
        risk_data = risk_res.json()
        assert "limits" in risk_data

        stop_res = await client.post("/api/v1/risk/emergency-stop?engage=true")
        assert stop_res.status_code == 200
        assert stop_res.json()["emergency_stop_engaged"] is True

        # Disengage
        stop_res2 = await client.post("/api/v1/risk/emergency-stop?engage=false")
        assert stop_res2.status_code == 200
        assert stop_res2.json()["emergency_stop_engaged"] is False

        # 6. /dashboard HTML view
        dash_res = await client.get("/dashboard")
        assert dash_res.status_code == 200
        assert "Trading System Operations Console" in dash_res.text
