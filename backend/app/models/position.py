from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class PositionBase(BaseModel):
    account_id: str
    ticket: int
    symbol: str
    side: Literal["BUY", "SELL"]
    volume: float = Field(..., gt=0.0)
    open_price: float
    current_price: float
    stop_loss: float | None = None
    take_profit: float | None = None
    initial_stop_loss: float | None = None
    profit: float = 0.0
    magic_number: int = 0


class PositionCreate(PositionBase):
    opened_at: datetime


class PositionSyncItem(BaseModel):
    ticket: int
    symbol: str
    side: Literal["BUY", "SELL"]
    volume: float
    open_price: float
    current_price: float
    stop_loss: float | None = None
    take_profit: float | None = None
    initial_stop_loss: float | None = None
    profit: float = 0.0
    magic_number: int = 0
    open_time: datetime | str | None = None


class PositionResponse(PositionBase):
    id: str
    is_closed: bool
    opened_at: datetime
    closed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
