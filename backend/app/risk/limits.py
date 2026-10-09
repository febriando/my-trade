from datetime import datetime, timezone, timedelta
from typing import List, Optional
from app.core.config import settings
from app.db.models import PositionModel, AccountModel


class RiskLimitChecker:
    """
    Enforces risk limits and defensive protection rules.
    """

    @staticmethod
    def validate_sl_tp(side: str, entry_price: float, stop_loss: float, take_profit: float) -> Optional[str]:
        if side.upper() == "BUY":
            if stop_loss >= entry_price:
                return f"Invalid BUY Stop Loss: SL ({stop_loss}) must be below Entry ({entry_price})"
            if take_profit <= entry_price:
                return f"Invalid BUY Take Profit: TP ({take_profit}) must be above Entry ({entry_price})"
        elif side.upper() == "SELL":
            if stop_loss <= entry_price:
                return f"Invalid SELL Stop Loss: SL ({stop_loss}) must be above Entry ({entry_price})"
            if take_profit >= entry_price:
                return f"Invalid SELL Take Profit: TP ({take_profit}) must be below Entry ({entry_price})"
        else:
            return f"Invalid order side: {side}"
        return None

    @staticmethod
    def check_emergency_stop() -> Optional[str]:
        if settings.RISK_EMERGENCY_STOP:
            return "Emergency stop is engaged. Trading disabled."
        return None

    @staticmethod
    def check_live_trading_safeguard() -> Optional[str]:
        if settings.TRADING_MODE == "LIVE" and not settings.LIVE_TRADING_ENABLED:
            return "Live trading mode requested but LIVE_TRADING_ENABLED safeguard is False."
        return None

    @staticmethod
    def check_spread(spread_points: float) -> Optional[str]:
        if spread_points > settings.RISK_MAX_SPREAD_POINTS:
            return f"Current spread ({spread_points} pts) exceeds maximum permissible spread ({settings.RISK_MAX_SPREAD_POINTS} pts)."
        return None

    @staticmethod
    def check_open_positions_limit(open_positions: List[PositionModel]) -> Optional[str]:
        if len(open_positions) >= settings.RISK_MAX_OPEN_POSITIONS:
            return f"Open positions count ({len(open_positions)}) reached maximum limit ({settings.RISK_MAX_OPEN_POSITIONS})."
        return None

    @staticmethod
    def check_symbol_exposure(
        symbol: str,
        incoming_volume: float,
        open_positions: List[PositionModel]
    ) -> Optional[str]:
        symbol_volume = sum(float(p.volume) for p in open_positions if p.symbol == symbol and not p.is_closed)
        total_volume = symbol_volume + incoming_volume
        if total_volume > settings.RISK_MAX_EXPOSURE_PER_SYMBOL:
            return f"Total volume for {symbol} ({total_volume:.2f} lots) exceeds max exposure per symbol ({settings.RISK_MAX_EXPOSURE_PER_SYMBOL:.2f} lots)."
        return None

    @staticmethod
    def check_total_exposure(
        incoming_volume: float,
        open_positions: List[PositionModel]
    ) -> Optional[str]:
        total_open = sum(float(p.volume) for p in open_positions if not p.is_closed)
        if (total_open + incoming_volume) > settings.RISK_MAX_TOTAL_EXPOSURE:
            return f"Total portfolio volume ({total_open + incoming_volume:.2f} lots) exceeds max portfolio exposure ({settings.RISK_MAX_TOTAL_EXPOSURE:.2f} lots)."
        return None

    @staticmethod
    def check_daily_loss(account: AccountModel, daily_loss_amount: float) -> Optional[str]:
        balance = float(account.balance)
        if balance <= 0:
            return "Account balance is zero or negative."
        daily_loss_pct = daily_loss_amount / balance
        if daily_loss_pct >= settings.RISK_MAX_DAILY_LOSS_PCT:
            return f"Daily loss ({daily_loss_pct*100:.2f}%) breached max daily loss limit ({settings.RISK_MAX_DAILY_LOSS_PCT*100:.2f}%)."
        return None
