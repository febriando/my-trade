from typing import Optional, Dict, Any
import numpy as np
import pandas as pd
from app.strategies.base import BaseStrategy
from app.models.signal import SignalCreate


class TrendEmaAtrStrategy(BaseStrategy):
    """
    Production-grade Trend Following Strategy utilizing Fast/Slow EMA crossovers
    and Average True Range (ATR) for volatility-adjusted dynamic Stop Loss and Take Profit.
    """
    def __init__(
        self,
        fast_ema: int = 9,
        slow_ema: int = 21,
        atr_period: int = 14,
        atr_sl_mult: float = 1.5,
        atr_tp_mult: float = 3.0,
        timeframe: str = "M15"
    ):
        parameters: Dict[str, Any] = {
            "fast_ema": fast_ema,
            "slow_ema": slow_ema,
            "atr_period": atr_period,
            "atr_sl_mult": atr_sl_mult,
            "atr_tp_mult": atr_tp_mult
        }
        super().__init__(name="TREND_EMA_ATR_V1", timeframe=timeframe, parameters=parameters)
        self.fast_ema = fast_ema
        self.slow_ema = slow_ema
        self.atr_period = atr_period
        self.atr_sl_mult = atr_sl_mult
        self.tp_sl_ratio = atr_tp_mult

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        data = df.copy()
        data["fast_ema"] = data["close"].ewm(span=self.fast_ema, adjust=False).mean()
        data["slow_ema"] = data["close"].ewm(span=self.slow_ema, adjust=False).mean()

        # True Range and ATR
        high_low = data["high"] - data["low"]
        high_close_prev = (data["high"] - data["close"].shift(1)).abs()
        low_close_prev = (data["low"] - data["close"].shift(1)).abs()
        tr = pd.concat([high_low, high_close_prev, low_close_prev], axis=1).max(axis=1)
        data["atr"] = tr.rolling(window=self.atr_period).mean()

        return data

    def analyze(self, symbol: str, df: pd.DataFrame) -> Optional[SignalCreate]:
        min_required = max(self.slow_ema, self.atr_period) + 5
        if df is None or len(df) < min_required:
            return None

        data = self.calculate_indicators(df)
        curr = data.iloc[-1]
        prev = data.iloc[-2]

        atr = curr["atr"]
        if pd.isna(atr) or atr <= 0:
            return None

        close = float(curr["close"])
        sl_distance = float(atr * self.atr_sl_mult)
        tp_distance = float(atr * self.tp_sl_ratio)

        # Bullish Crossover: Fast EMA crosses above Slow EMA
        if prev["fast_ema"] <= prev["slow_ema"] and curr["fast_ema"] > curr["slow_ema"]:
            sl = round(close - sl_distance, 5)
            tp = round(close + tp_distance, 5)
            return SignalCreate(
                strategy_name=self.name,
                symbol=symbol,
                direction="BUY",
                entry_price=round(close, 5),
                stop_loss=sl,
                take_profit=tp,
                confidence=0.85,
                timeframe=self.timeframe,
                raw_payload={
                    "fast_ema": float(curr["fast_ema"]),
                    "slow_ema": float(curr["slow_ema"]),
                    "atr": float(atr)
                }
            )

        # Bearish Crossover: Fast EMA crosses below Slow EMA
        if prev["fast_ema"] >= prev["slow_ema"] and curr["fast_ema"] < curr["slow_ema"]:
            sl = round(close + sl_distance, 5)
            tp = round(close - tp_distance, 5)
            return SignalCreate(
                strategy_name=self.name,
                symbol=symbol,
                direction="SELL",
                entry_price=round(close, 5),
                stop_loss=sl,
                take_profit=tp,
                confidence=0.85,
                timeframe=self.timeframe,
                raw_payload={
                    "fast_ema": float(curr["fast_ema"]),
                    "slow_ema": float(curr["slow_ema"]),
                    "atr": float(atr)
                }
            )

        return None
