from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class OrderBase(BaseModel):
    account_id: str
    idempotency_key: str
    symbol: str
    side: Literal["BUY", "SELL"]
    order_type: Literal["MARKET", "LIMIT", "STOP", "MODIFY"] = "MARKET"
    requested_volume: float = Field(..., gt=0.0)
    stop_loss: float
    take_profit: float
    magic_number: int = 0
    comment: str | None = None


class OrderCreate(OrderBase):
    signal_id: str | None = None


class OrderCommand(BaseModel):
    """
    Format dispatched to MT5 EA execution bridge
    """
    request_id: str
    idempotency_key: str
    command: Literal["ORDER_SEND", "POSITION_MODIFY", "POSITION_CLOSE"] = "ORDER_SEND"
    symbol: str
    side: Literal["BUY", "SELL", "CLOSE"] = "BUY"
    volume: float = 0.0
    ticket: int | None = None
    order_type: str = "MARKET"
    stop_loss: float = 0.0
    take_profit: float = 0.0
    magic_number: int = 0
    comment: str | None = None


class OrderResponse(OrderBase):
    id: str
    signal_id: str | None = None
    filled_volume: float
    status: str
    failure_reason: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
