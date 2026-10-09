from typing import Dict, Any, Literal
from dataclasses import dataclass, asdict
from app.core.config import settings
from app.core.logging import logger


@dataclass
class RiskProfileDefinition:
    name: str
    label: str
    description: str
    max_risk_per_trade_pct: float
    max_daily_loss_pct: float
    max_weekly_loss_pct: float
    max_open_positions: int
    max_exposure_per_symbol: float
    max_total_exposure: float
    max_spread_points: float
    break_even_trigger_usd: float
    trailing_stop_distance_points: float
    color_theme: str
    break_even_trigger_r: float = 1.00
    trailing_stop_trigger_r: float = 1.50
    trailing_stop_distance_r: float = 1.00
    trailing_stop_atr_multiplier: float = 2.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


RISK_PROFILES: Dict[str, RiskProfileDefinition] = {
    "LOW": RiskProfileDefinition(
        name="LOW",
        label="Low Risk (Conservative)",
        description="Preservation of capital. Max 0.5% risk, 1 open position, tight spread filter (25 pts), fast BE lock at +$0.75 or 0.75R.",
        max_risk_per_trade_pct=0.005,
        max_daily_loss_pct=0.015,
        max_weekly_loss_pct=0.030,
        max_open_positions=1,
        max_exposure_per_symbol=2.00,
        max_total_exposure=2.00,
        max_spread_points=25.0,
        break_even_trigger_usd=0.75,
        trailing_stop_distance_points=80.0,
        color_theme="success",
        break_even_trigger_r=0.75,
        trailing_stop_trigger_r=1.20,
        trailing_stop_distance_r=0.75,
        trailing_stop_atr_multiplier=1.5
    ),
    "NORMAL": RiskProfileDefinition(
        name="NORMAL",
        label="Normal Risk (Balanced)",
        description="Standard balanced parameters. 1.0% risk, max 2 open positions, 35 pts spread tolerance, +$1.00 or 1.0R BE lock.",
        max_risk_per_trade_pct=0.010,
        max_daily_loss_pct=0.030,
        max_weekly_loss_pct=0.060,
        max_open_positions=2,
        max_exposure_per_symbol=10.00,
        max_total_exposure=15.00,
        max_spread_points=35.0,
        break_even_trigger_usd=1.00,
        trailing_stop_distance_points=100.0,
        color_theme="primary",
        break_even_trigger_r=1.00,
        trailing_stop_trigger_r=1.50,
        trailing_stop_distance_r=1.00,
        trailing_stop_atr_multiplier=2.0
    ),
    "HIGH": RiskProfileDefinition(
        name="HIGH",
        label="High Risk (Aggressive)",
        description="Maximum compounding & momentum. 2.5% risk, max 5 open positions, 50 pts spread tolerance, +$1.50 or 1.5R BE lock.",
        max_risk_per_trade_pct=0.025,
        max_daily_loss_pct=0.080,
        max_weekly_loss_pct=0.150,
        max_open_positions=5,
        max_exposure_per_symbol=25.00,
        max_total_exposure=50.00,
        max_spread_points=50.0,
        break_even_trigger_usd=1.50,
        trailing_stop_distance_points=150.0,
        color_theme="danger",
        break_even_trigger_r=1.50,
        trailing_stop_trigger_r=2.00,
        trailing_stop_distance_r=1.50,
        trailing_stop_atr_multiplier=2.5
    )
}


def get_current_risk_profile() -> RiskProfileDefinition:
    active_name = getattr(settings, "RISK_PROFILE", "NORMAL").upper()
    return RISK_PROFILES.get(active_name, RISK_PROFILES["NORMAL"])


def apply_risk_profile(mode_name: str) -> RiskProfileDefinition:
    mode_upper = mode_name.upper().strip()
    if mode_upper not in RISK_PROFILES:
        raise ValueError(f"Invalid risk mode: '{mode_name}'. Valid modes are: {list(RISK_PROFILES.keys())}")

    profile = RISK_PROFILES[mode_upper]
    settings.RISK_PROFILE = profile.name
    settings.RISK_MAX_RISK_PER_TRADE_PCT = profile.max_risk_per_trade_pct
    settings.RISK_MAX_DAILY_LOSS_PCT = profile.max_daily_loss_pct
    settings.RISK_MAX_WEEKLY_LOSS_PCT = profile.max_weekly_loss_pct
    settings.RISK_MAX_OPEN_POSITIONS = profile.max_open_positions
    settings.RISK_MAX_EXPOSURE_PER_SYMBOL = profile.max_exposure_per_symbol
    settings.RISK_MAX_TOTAL_EXPOSURE = profile.max_total_exposure
    settings.RISK_MAX_SPREAD_POINTS = profile.max_spread_points
    settings.BREAK_EVEN_TRIGGER_USD = profile.break_even_trigger_usd
    settings.TRAILING_STOP_DISTANCE_POINTS = profile.trailing_stop_distance_points

    # Quantitative adaptive parameters
    settings.BREAK_EVEN_TRIGGER_R = profile.break_even_trigger_r
    settings.TRAILING_STOP_TRIGGER_R = profile.trailing_stop_trigger_r
    settings.TRAILING_STOP_DISTANCE_R = profile.trailing_stop_distance_r
    settings.TRAILING_STOP_ATR_MULTIPLIER = profile.trailing_stop_atr_multiplier

    logger.info(f"[RISK_PROFILE] Switched to {profile.name} ({profile.label})")
    return profile
