import pytest
import pandas as pd
import numpy as np
from app.db.database import AsyncSessionLocal, init_db
from app.db.repositories.account_repository import AccountRepository
from app.models.account import AccountCreate
from app.models.risk import SymbolSpec, RiskEvaluationRequest
from app.risk.position_sizing import PositionSizer
from app.risk.manager import RiskManager
from app.strategies.example_strategy import TrendEmaAtrStrategy
from app.core.config import settings


@pytest.fixture(autouse=True)
async def setup_database():
    await init_db()


def test_position_sizing_calculation():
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

    # $10,000 Equity, 1% risk = $100
    # Entry 2660.00, SL 2650.00 (10.00 distance = 1000 ticks)
    # Loss per lot = 1000 * 1.0 = $1,000
    # Expected lot = $100 / $1000 = 0.10 lot
    lot, risk_amount = PositionSizer.calculate_lot_size(
        equity=10000.0,
        risk_pct=0.01,
        entry_price=2660.00,
        stop_loss=2650.00,
        spec=spec
    )
    assert lot == 0.10
    assert abs(risk_amount - 100.0) < 1e-4

    # Min lot boundary
    lot_small, _ = PositionSizer.calculate_lot_size(
        equity=500.0,
        risk_pct=0.01,
        entry_price=2660.00,
        stop_loss=2650.00,
        spec=spec
    )
    assert lot_small == 0.01 or lot_small == 0.0


def test_strategy_signal_generation():
    strategy = TrendEmaAtrStrategy(fast_ema=3, slow_ema=7, atr_period=5)

    # 20 flat bars, 1 dip bar, then 1 sharp breakout bar to trigger bullish crossover
    prices = [100.0] * 20 + [95.0] + [110.0]
    n_bars = len(prices)
    dates = pd.date_range("2026-01-01", periods=n_bars, freq="15min")

    df = pd.DataFrame({
        "open": prices,
        "high": [p + 1.0 for p in prices],
        "low": [p - 1.0 for p in prices],
        "close": prices,
        "volume": [100] * n_bars
    }, index=dates)

    signal = strategy.analyze("XAUUSD", df)
    assert signal is not None
    assert signal.symbol == "XAUUSD"
    assert signal.direction == "BUY"
    assert signal.entry_price == 110.0
    assert signal.stop_loss < signal.entry_price
    assert signal.take_profit > signal.entry_price


@pytest.mark.asyncio
async def test_risk_manager_approval_and_rejections():
    async with AsyncSessionLocal() as session:
        acc_repo = AccountRepository(session)
        await acc_repo.upsert(AccountCreate(
            account_id="ACC_RISK_TEST",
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

        risk_mgr = RiskManager(session)
        spec = SymbolSpec(name="XAUUSD", tick_size=0.01, tick_value=1.0, min_lot=0.01, max_lot=50.0, lot_step=0.01)

        # 1. Valid BUY Trade
        valid_req = RiskEvaluationRequest(
            account_id="ACC_RISK_TEST",
            symbol="XAUUSD",
            side="BUY",
            entry_price=2660.0,
            stop_loss=2650.0,
            take_profit=2680.0,
            spread_points=15.0
        )
        res = await risk_mgr.evaluate_order(valid_req, spec)
        assert res.is_approved is True
        assert res.calculated_volume == 0.10
        assert len(res.rejection_reasons) == 0

        # 2. Invalid SL Geometry (BUY with SL >= Entry)
        bad_sl_req = RiskEvaluationRequest(
            account_id="ACC_RISK_TEST",
            symbol="XAUUSD",
            side="BUY",
            entry_price=2660.0,
            stop_loss=2670.0,  # Invalid
            take_profit=2680.0,
            spread_points=15.0
        )
        bad_res = await risk_mgr.evaluate_order(bad_sl_req, spec)
        assert bad_res.is_approved is False
        assert any("Invalid BUY Stop Loss" in r for r in bad_res.rejection_reasons)

        # 3. Spread Limit Breach
        wide_spread_req = RiskEvaluationRequest(
            account_id="ACC_RISK_TEST",
            symbol="XAUUSD",
            side="BUY",
            entry_price=2660.0,
            stop_loss=2650.0,
            take_profit=2680.0,
            spread_points=60.0  # Max is 35
        )
        spread_res = await risk_mgr.evaluate_order(wide_spread_req, spec)
        assert spread_res.is_approved is False
        assert any("exceeds maximum permissible spread" in r for r in spread_res.rejection_reasons)
