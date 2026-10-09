from datetime import datetime, timezone
from typing import Literal, Any
from pydantic import BaseModel, ConfigDict, Field


class SignalBase(BaseModel):
    strategy_name: str
    symbol: str
    direction: Literal["BUY", "SELL"]
    entry_price: float
    stop_loss: float
    take_profit: float
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    timeframe: str = "M15"
    raw_payload: dict[str, Any] | None = None


class SignalCreate(SignalBase):
    pass


class SignalResponse(SignalBase):
    id: str
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
