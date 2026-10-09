import os
from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # General
    ENVIRONMENT: Literal["development", "staging", "production"] = "development"
    PROJECT_NAME: str = "MT5 Automated Trading System"
    API_V1_STR: str = "/api/v1"
    SECRET_KEY: str = Field(
        default="change-this-secure-random-secret-key-in-production-min-32-chars",
        description="Application secret key for JWT/tokens"
    )
    BRIDGE_API_KEY: str = Field(
        default="mt5-bridge-secret-token-key-2026",
        description="Shared secret API key for MT5 EA communication"
    )

    # Trading Mode & Safeguards
    TRADING_MODE: Literal["BACKTEST", "PAPER", "DEMO", "LIVE"] = "DEMO"
    LIVE_TRADING_ENABLED: bool = Field(
        default=False,
        description="Master safeguard. Must be explicitly set to True to execute real orders"
    )

    # MT5 Bridge Parameters
    MT5_ACCOUNT_ID: str = "10928374"
    MT5_BROKER: str = "MetaQuotes-Demo"
    MT5_SERVER: str = "MetaQuotes-Demo"
    MT5_MAGIC_NUMBER: int = 202601
    MT5_HEARTBEAT_TIMEOUT_SECONDS: int = 30

    # PostgreSQL Database
    DATABASE_URL: str = Field(
        default="sqlite+aiosqlite:///./test_trading.db",
        description="Async database connection string"
    )
    POSTGRES_SERVER: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_DB: str = "trading_db"

    # Redis Cache & Locks
    REDIS_URL: str = Field(
        default="redis://localhost:6379/0",
        description="Redis connection URL"
    )
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: str | None = None

    # Risk Management Constraints
    RISK_PROFILE: Literal["LOW", "NORMAL", "HIGH"] = "NORMAL"
    RISK_MAX_RISK_PER_TRADE_PCT: float = 0.01
    RISK_MAX_DAILY_LOSS_PCT: float = 0.03
    RISK_MAX_WEEKLY_LOSS_PCT: float = 0.06
    RISK_MAX_OPEN_POSITIONS: int = 5
    RISK_MAX_EXPOSURE_PER_SYMBOL: float = 10.0
    RISK_MAX_TOTAL_EXPOSURE: float = 20.0
    RISK_MAX_CONSECUTIVE_LOSSES: int = 3
    RISK_COOLDOWN_MINUTES_AFTER_LOSS: int = 30
    RISK_MAX_SPREAD_POINTS: int = 35
    RISK_EMERGENCY_STOP: bool = False

    # Trailing Stop & Break-Even Safeguards
    TRAILING_STOP_ENABLED: bool = True
    TRAILING_STOP_MODE: Literal["DYNAMIC_HYBRID", "R_MULTIPLE", "ATR", "STATIC_POINTS"] = "DYNAMIC_HYBRID"
    BREAK_EVEN_TRIGGER_R: float = 1.0
    BREAK_EVEN_OFFSET_POINTS: float = 5.0
    BREAK_EVEN_TRIGGER_USD: float = 1.00
    TRAILING_STOP_TRIGGER_R: float = 1.5
    TRAILING_STOP_DISTANCE_R: float = 1.0
    TRAILING_STOP_ATR_MULTIPLIER: float = 2.0
    TRAILING_STOP_TRIGGER_USD: float = 2.00
    TRAILING_STOP_DISTANCE_POINTS: float = 100.0
    TRAILING_STOP_STEP_POINTS: float = 25.0
    TRAILING_STOP_MIN_DISTANCE_POINTS: float = 15.0

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: Literal["json", "text"] = "json"


settings = Settings()
