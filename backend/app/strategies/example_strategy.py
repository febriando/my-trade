from typing import Optional, Dict, Any
import numpy as np
import pandas as pd
from app.strategies.base import BaseStrategy
from app.models.signal import SignalCreate


class TrendEmaAtrStrategy(BaseStrategy):
    """
    Institutional Multi-Timeframe Trend-Following & Volatility-Regime Strategy.
    Features:
    - Multi-Period Macro Baseline (EMA 50): Restricts trades strictly to directional macro regimes.
    - Crossover & EMA Retracement Entry: Avoids chasing overextended moves.
    - RSI Momentum & Exhaustion Guard: Prevents buying into overbought tops or selling into oversold bottoms.
    - Asymmetric Volatility Buffer: Volatility-adjusted 2.5x ATR Stop Loss and 4.5x ATR Take Profit (1:1.8+ RRR).
    """
    def __init__(
        self,
        fast_ema: int = 8,
        slow_ema: int = 21,
        baseline_ema: int = 50,
        atr_period: int = 14,
        atr_sl_mult: float = 2.5,
        atr_tp_mult: float = 4.5,
        rsi_period: int = 14,
        rsi_max_buy: float = 80.0,
        rsi_min_sell: float = 20.0,
        timeframe: str = "M15",
        parameters: Optional[Dict[str, Any]] = None
    ):
        params: Dict[str, Any] = {
            "fast_ema": fast_ema,
            "slow_ema": slow_ema,
            "baseline_ema": baseline_ema,
            "atr_period": atr_period,
            "atr_sl_mult": atr_sl_mult,
            "atr_tp_mult": atr_tp_mult,
            "rsi_period": rsi_period,
            "rsi_max_buy": rsi_max_buy,
            "rsi_min_sell": rsi_min_sell
        }
        if parameters:
            params.update(parameters)
        super().__init__(name="TREND_EMA_ATR_V1", timeframe=timeframe, parameters=params)
        self.fast_ema = fast_ema
        self.slow_ema = slow_ema
        self.baseline_ema = baseline_ema
        self.atr_period = atr_period
        self.atr_sl_mult = atr_sl_mult
        self.tp_sl_ratio = atr_tp_mult
        self.rsi_period = rsi_period
        self.rsi_max_buy = rsi_max_buy
        self.rsi_min_sell = rsi_min_sell

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        data = df.copy()
        data["fast_ema"] = data["close"].ewm(span=self.fast_ema, adjust=False).mean()
        data["slow_ema"] = data["close"].ewm(span=self.slow_ema, adjust=False).mean()
        data["baseline_ema"] = data["close"].ewm(span=self.baseline_ema, min_periods=self.slow_ema, adjust=False).mean()

        # True Range and ATR
        high_low = data["high"] - data["low"]
        high_close_prev = (data["high"] - data["close"].shift(1)).abs()
        low_close_prev = (data["low"] - data["close"].shift(1)).abs()
        tr = pd.concat([high_low, high_close_prev, low_close_prev], axis=1).max(axis=1)
        data["atr"] = tr.rolling(window=self.atr_period).mean()

        # RSI Momentum
        delta = data["close"].diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        avg_gain = gain.ewm(alpha=1/self.rsi_period, min_periods=self.slow_ema, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1/self.rsi_period, min_periods=self.slow_ema, adjust=False).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        data["rsi"] = (100.0 - (100.0 / (1.0 + rs))).fillna(50.0)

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

        # Bullish Evaluation:
        # Crossover OR pullback into fast EMA band, confirmed by baseline regime & non-exhausted RSI
        bull_cross = (prev["fast_ema"] <= prev["slow_ema"] and curr["fast_ema"] > curr["slow_ema"])
        bull_pullback = (curr["low"] <= curr["fast_ema"] and close > curr["fast_ema"])
        bull_regime = (
            curr["fast_ema"] > curr["slow_ema"]
            and close >= curr["baseline_ema"]
            and curr["rsi"] >= 45.0
            and curr["rsi"] <= self.rsi_max_buy
        )

        if (bull_cross or bull_pullback) and bull_regime:
            sl = round(close - sl_distance, 5)
            tp = round(close + tp_distance, 5)
            return SignalCreate(
                strategy_name=self.name,
                symbol=symbol,
                direction="BUY",
                entry_price=round(close, 5),
                stop_loss=sl,
                take_profit=tp,
                confidence=0.88,
                timeframe=self.timeframe,
                raw_payload={
                    "fast_ema": float(curr["fast_ema"]),
                    "slow_ema": float(curr["slow_ema"]),
                    "baseline_ema": float(curr["baseline_ema"]),
                    "atr": float(atr),
                    "rsi": float(curr["rsi"]),
                    "trigger_type": "CROSSOVER" if bull_cross else "PULLBACK"
                }
            )

        # Bearish Evaluation:
        # Crossunder OR pullback into fast EMA band from below, confirmed by baseline regime & non-exhausted RSI
        bear_cross = (prev["fast_ema"] >= prev["slow_ema"] and curr["fast_ema"] < curr["slow_ema"])
        bear_pullback = (curr["high"] >= curr["fast_ema"] and close < curr["fast_ema"])
        bear_regime = (
            curr["fast_ema"] < curr["slow_ema"]
            and close <= curr["baseline_ema"]
            and curr["rsi"] <= 55.0
            and curr["rsi"] >= self.rsi_min_sell
        )

        if (bear_cross or bear_pullback) and bear_regime:
            sl = round(close + sl_distance, 5)
            tp = round(close - tp_distance, 5)
            return SignalCreate(
                strategy_name=self.name,
                symbol=symbol,
                direction="SELL",
                entry_price=round(close, 5),
                stop_loss=sl,
                take_profit=tp,
                confidence=0.88,
                timeframe=self.timeframe,
                raw_payload={
                    "fast_ema": float(curr["fast_ema"]),
                    "slow_ema": float(curr["slow_ema"]),
                    "baseline_ema": float(curr["baseline_ema"]),
                    "atr": float(atr),
                    "rsi": float(curr["rsi"]),
                    "trigger_type": "CROSSOVER" if bear_cross else "PULLBACK"
                }
            )

        return None
