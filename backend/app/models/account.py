from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class AccountBase(BaseModel):
    account_id: str
    broker: str
    server: str
    currency: str = "USD"
    leverage: int = 100
    balance: float = 0.0
    equity: float = 0.0
    margin: float = 0.0
    free_margin: float = 0.0
    floating_profit: float = 0.0


class AccountCreate(AccountBase):
    pass


class AccountUpdate(BaseModel):
    balance: float | None = None
    equity: float | None = None
    margin: float | None = None
    free_margin: float | None = None
    floating_profit: float | None = None


class AccountResponse(AccountBase):
    id: str
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
