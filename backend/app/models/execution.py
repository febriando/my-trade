from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ExecutionBase(BaseModel):
    order_id: str
    ticket: int
    broker_order_id: str | None = None
    symbol: str
    side: Literal["BUY", "SELL"]
    volume: float
    price: float
    commission: float = 0.0
    swap: float = 0.0
    executed_at: datetime


class ExecutionCreate(ExecutionBase):
    pass


class ExecutionCallback(BaseModel):
    """
    Format received from MT5 EA after order execution
    """
    request_id: str
    idempotency_key: str
    account_id: str
    status: Literal["FILLED", "REJECTED", "FAILED"]
    retcode: int
    retcode_description: str
    ticket: int | None = None
    symbol: str
    side: Literal["BUY", "SELL"]
    volume: float
    price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    execution_time: datetime | str | None = None
    error_message: str | None = None


class ExecutionResponse(ExecutionBase):
    id: str

    model_config = ConfigDict(from_attributes=True)
