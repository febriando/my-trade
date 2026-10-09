import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import numpy as np
import pandas as pd
from app.models.risk import SymbolSpec
from app.strategies.example_strategy import TrendEmaAtrStrategy
from backtests.backtest_engine import BacktestEngine


def generate_synthetic_gold_data(bars: int = 1000) -> pd.DataFrame:
    """
    Generate synthetic historical M15 bars for XAUUSD with realistic trending and mean-reverting regimes.
    """
    np.random.seed(42)
    dates = pd.date_range("2026-01-01", periods=bars, freq="15min")
    price = 2650.0
    prices = []
    
    for _ in range(bars):
        step = np.random.normal(loc=0.05, scale=1.5)
        price += step
        prices.append(price)

    highs = [p + abs(np.random.normal(0, 1.2)) for p in prices]
    lows = [p - abs(np.random.normal(0, 1.2)) for p in prices]
    opens = [p - np.random.normal(0, 0.5) for p in prices]

    return pd.DataFrame({
        "open": opens,
        "high": highs,
        "low": lows,
        "close": prices,
        "volume": [np.random.randint(100, 500) for _ in range(bars)]
    }, index=dates)


def main():
    print("==========================================================")
    print(" MT5 AUTOMATED TRADING SYSTEM - BACKTEST RUNNER")
    print("==========================================================")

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

    df = generate_synthetic_gold_data(bars=1200)
    train_df, val_df, test_df = BacktestEngine.train_val_test_split(df, 0.6, 0.2)

    strategy = TrendEmaAtrStrategy(fast_ema=8, slow_ema=21, baseline_ema=50, atr_period=14, atr_sl_mult=2.5, atr_tp_mult=4.5)
    engine = BacktestEngine(symbol="XAUUSD", spec=spec, initial_balance=10000.0, risk_pct=0.01)

    print(f"Data Split: Train={len(train_df)} | Validation={len(val_df)} | Out-of-Sample Test={len(test_df)}")
    print("\n--- Running Out-of-Sample Test ---")
    results = engine.run(strategy, test_df)

    print(f"Initial Balance  : ${results['initial_balance']:,.2f}")
    print(f"Final Balance    : ${results['final_balance']:,.2f}")
    print(f"Net Profit       : ${results['net_profit']:,.2f} ({results['return_pct']}%)")
    print(f"Total Trades     : {results['total_trades']}")
    print(f"Win Rate         : {results['win_rate_pct']}% ({results['win_trades']} wins / {results['loss_trades']} losses)")
    print(f"Profit Factor    : {results['profit_factor']}")
    print(f"Expectancy       : ${results['expectancy']}")
    print(f"Max Drawdown     : ${results['max_drawdown']} ({results['max_drawdown_pct']}%)")
    print(f"Sharpe Ratio     : {results['sharpe_ratio']}")
    print("==========================================================")


if __name__ == "__main__":
    main()
