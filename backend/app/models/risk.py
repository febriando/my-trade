from datetime import datetime
from typing import Literal, Any
from pydantic import BaseModel, ConfigDict, Field


class SymbolSpec(BaseModel):
    name: str
    point: float = 0.01
    digits: int = 2
    tick_size: float = 0.01
    tick_value: float = 1.0
    contract_size: float = 100.0
    min_lot: float = 0.01
    max_lot: float = 100.0
    lot_step: float = 0.01
    stops_level: int = 0
    spread_points: float = 0.0


class RiskEvaluationRequest(BaseModel):
    account_id: str
    symbol: str
    side: Literal["BUY", "SELL"]
    entry_price: float
    stop_loss: float
    take_profit: float
    spread_points: float = 10.0


class RiskEvaluationResult(BaseModel):
    is_approved: bool
    calculated_volume: float
    rejection_reasons: list[str] = []
    risk_amount_currency: float = 0.0
    risk_pct_used: float = 0.0
    account_equity: float = 0.0


class RiskEventCreate(BaseModel):
    rule_name: str
    severity: Literal["INFO", "WARNING", "BREACH", "CRITICAL"]
    description: str
    context: dict[str, Any] = {}


class AuditLogCreate(BaseModel):
    entity_type: str
    entity_id: str
    action: str
    actor: str
    payload: dict[str, Any] = {}
