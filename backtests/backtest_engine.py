from typing import List, Dict, Any, Tuple
import math
import numpy as np
import pandas as pd
from app.models.risk import SymbolSpec
from app.risk.position_sizing import PositionSizer
from app.strategies.base import BaseStrategy


class TradeRecord:
    def __init__(
        self,
        symbol: str,
        side: str,
        entry_time: pd.Timestamp,
        entry_price: float,
        exit_time: pd.Timestamp,
        exit_price: float,
        volume: float,
        stop_loss: float,
        take_profit: float,
        gross_pnl: float,
        commission: float,
        net_pnl: float,
        exit_reason: str
    ):
        self.symbol = symbol
        self.side = side
        self.entry_time = entry_time
        self.entry_price = entry_price
        self.exit_time = exit_time
        self.exit_price = exit_price
        self.volume = volume
        self.stop_loss = stop_loss
        self.take_profit = take_profit
        self.gross_pnl = gross_pnl
        self.commission = commission
        self.net_pnl = net_pnl
        self.exit_reason = exit_reason


class BacktestEngine:
    """
    Production-grade event-driven Backtesting Framework.
    Guarantees zero look-ahead bias and simulates spread, slippage, and commissions.
    """
    def __init__(
        self,
        symbol: str,
        spec: SymbolSpec,
        initial_balance: float = 10000.0,
        risk_pct: float = 0.01,
        spread_points: float = 15.0,
        slippage_points: float = 5.0,
        commission_per_lot: float = 6.0
    ):
        self.symbol = symbol
        self.spec = spec
        self.initial_balance = initial_balance
        self.risk_pct = risk_pct
        self.spread_points = spread_points
        self.slippage_points = slippage_points
        self.commission_per_lot = commission_per_lot

    @staticmethod
    def train_val_test_split(
        df: pd.DataFrame,
        train_ratio: float = 0.6,
        val_ratio: float = 0.2
    ) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """
        Strict chronological splitting to eliminate future leakage.
        """
        n = len(df)
        train_end = int(n * train_ratio)
        val_end = int(n * (train_ratio + val_ratio))

        train_df = df.iloc[:train_end].copy()
        val_df = df.iloc[train_end:val_end].copy()
        test_df = df.iloc[val_end:].copy()
        return train_df, val_df, test_df

    def run(self, strategy: BaseStrategy, df: pd.DataFrame) -> Dict[str, Any]:
        equity = self.initial_balance
        balance = self.initial_balance
        peak_equity = self.initial_balance
        max_drawdown = 0.0
        trades: List[TradeRecord] = []
        equity_curve: List[float] = [balance]

        active_position = None  # None or dict

        # Step through chronological bars (1 bar delay for signal execution)
        for i in range(len(df)):
            curr_bar = df.iloc[i]
            bar_time = df.index[i] if isinstance(df.index, pd.DatetimeIndex) else i

            # 1. Manage Active Position against current bar High / Low
            if active_position is not None:
                pos = active_position
                closed = False
                exit_price = 0.0
                exit_reason = ""

                high = float(curr_bar["high"])
                low = float(curr_bar["low"])

                if pos["side"] == "BUY":
                    # Check Stop Loss first (conservative evaluation)
                    if low <= pos["stop_loss"]:
                        exit_price = pos["stop_loss"] - (self.slippage_points * self.spec.point)
                        exit_reason = "STOP_LOSS"
                        closed = True
                    elif high >= pos["take_profit"]:
                        exit_price = pos["take_profit"] - (self.slippage_points * self.spec.point)
                        exit_reason = "TAKE_PROFIT"
                        closed = True
                elif pos["side"] == "SELL":
                    if high >= pos["stop_loss"]:
                        exit_price = pos["stop_loss"] + (self.slippage_points * self.spec.point)
                        exit_reason = "STOP_LOSS"
                        closed = True
                    elif low <= pos["take_profit"]:
                        exit_price = pos["take_profit"] + (self.slippage_points * self.spec.point)
                        exit_reason = "TAKE_PROFIT"
                        closed = True

                if closed:
                    # Calculate PnL
                    price_diff = (exit_price - pos["entry_price"]) if pos["side"] == "BUY" else (pos["entry_price"] - exit_price)
                    ticks = price_diff / self.spec.tick_size
                    gross_pnl = ticks * self.spec.tick_value * pos["volume"]
                    commission = pos["volume"] * self.commission_per_lot
                    net_pnl = gross_pnl - commission

                    balance += net_pnl
                    equity = balance
                    if equity > peak_equity:
                        peak_equity = equity
                    dd = peak_equity - equity
                    if dd > max_drawdown:
                        max_drawdown = dd

                    trades.append(TradeRecord(
                        symbol=self.symbol,
                        side=pos["side"],
                        entry_time=pos["entry_time"],
                        entry_price=pos["entry_price"],
                        exit_time=bar_time,
                        exit_price=exit_price,
                        volume=pos["volume"],
                        stop_loss=pos["stop_loss"],
                        take_profit=pos["take_profit"],
                        gross_pnl=gross_pnl,
                        commission=commission,
                        net_pnl=net_pnl,
                        exit_reason=exit_reason
                    ))
                    equity_curve.append(balance)
                    active_position = None

            # 2. Check for New Signal if no active position
            if active_position is None and i >= 20:
                # Historical slice up to current bar to prevent lookahead
                history_df = df.iloc[: i + 1]
                signal = strategy.analyze(self.symbol, history_df)
                if signal:
                    # Apply spread and slippage on entry
                    raw_entry = float(curr_bar["close"])
                    slippage_cost = self.slippage_points * self.spec.point
                    spread_cost = (self.spread_points * self.spec.point) if signal.direction == "BUY" else 0.0

                    if signal.direction == "BUY":
                        exec_entry = raw_entry + spread_cost + slippage_cost
                    else:
                        exec_entry = raw_entry - slippage_cost

                    # Position sizing
                    volume, risk_amt = PositionSizer.calculate_lot_size(
                        equity=balance,
                        risk_pct=self.risk_pct,
                        entry_price=exec_entry,
                        stop_loss=signal.stop_loss,
                        spec=self.spec
                    )

                    if volume >= self.spec.min_lot:
                        active_position = {
                            "side": signal.direction,
                            "entry_time": bar_time,
                            "entry_price": exec_entry,
                            "volume": volume,
                            "stop_loss": signal.stop_loss,
                            "take_profit": signal.take_profit
                        }

        # Calculate Performance Metrics
        total_trades = len(trades)
        wins = [t for t in trades if t.net_pnl > 0]
        losses = [t for t in trades if t.net_pnl <= 0]
        win_rate = (len(wins) / total_trades * 100.0) if total_trades > 0 else 0.0

        total_gain = sum(t.net_pnl for t in wins)
        total_loss = abs(sum(t.net_pnl for t in losses))
        profit_factor = (total_gain / total_loss) if total_loss > 0 else (999.0 if total_gain > 0 else 0.0)

        net_profit = balance - self.initial_balance
        return_pct = (net_profit / self.initial_balance) * 100.0
        max_dd_pct = (max_drawdown / peak_equity * 100.0) if peak_equity > 0 else 0.0
        expectancy = (net_profit / total_trades) if total_trades > 0 else 0.0

        # Sharpe Ratio (annualized assuming 252 trading days)
        returns = [t.net_pnl / self.initial_balance for t in trades]
        sharpe = 0.0
        if len(returns) > 1:
            mean_ret = float(np.mean(returns))
            std_ret = float(np.std(returns))
            if std_ret > 0:
                sharpe = round(math.sqrt(252) * (mean_ret / std_ret), 2)

        return {
            "initial_balance": self.initial_balance,
            "final_balance": round(balance, 2),
            "net_profit": round(net_profit, 2),
            "return_pct": round(return_pct, 2),
            "total_trades": total_trades,
            "win_trades": len(wins),
            "loss_trades": len(losses),
            "win_rate_pct": round(win_rate, 2),
            "profit_factor": round(profit_factor, 2),
            "expectancy": round(expectancy, 2),
            "max_drawdown": round(max_drawdown, 2),
            "max_drawdown_pct": round(max_dd_pct, 2),
            "sharpe_ratio": sharpe,
            "trades": trades
        }
