import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    String,
    Integer,
    Numeric,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    BigInteger,
    JSON
)
from sqlalchemy.orm import relationship
from app.db.database import Base


def utc_now():
    return datetime.now(timezone.utc)


def generate_uuid():
    return str(uuid.uuid4())


class AccountModel(Base):
    __tablename__ = "accounts"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    account_id = Column(String(64), unique=True, nullable=False, index=True)
    broker = Column(String(128), nullable=False)
    server = Column(String(128), nullable=False)
    currency = Column(String(10), nullable=False, default="USD")
    leverage = Column(Integer, nullable=False, default=100)
    balance = Column(Numeric(18, 4), nullable=False, default=0.0)
    equity = Column(Numeric(18, 4), nullable=False, default=0.0)
    margin = Column(Numeric(18, 4), nullable=False, default=0.0)
    free_margin = Column(Numeric(18, 4), nullable=False, default=0.0)
    floating_profit = Column(Numeric(18, 4), nullable=False, default=0.0)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class SymbolModel(Base):
    __tablename__ = "symbols"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(32), unique=True, nullable=False, index=True)
    description = Column(String(255), nullable=True)
    digits = Column(Integer, nullable=False, default=2)
    point = Column(Numeric(18, 8), nullable=False, default=0.01)
    tick_size = Column(Numeric(18, 8), nullable=False, default=0.01)
    tick_value = Column(Numeric(18, 8), nullable=False, default=1.0)
    contract_size = Column(Numeric(18, 4), nullable=False, default=100.0)
    min_lot = Column(Numeric(10, 4), nullable=False, default=0.01)
    max_lot = Column(Numeric(10, 4), nullable=False, default=100.0)
    lot_step = Column(Numeric(10, 4), nullable=False, default=0.01)
    is_active = Column(Boolean, nullable=False, default=True)


class StrategyModel(Base):
    __tablename__ = "strategies"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(64), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    parameters = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class SignalModel(Base):
    __tablename__ = "signals"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    strategy_name = Column(String(64), nullable=False, index=True)
    symbol = Column(String(32), nullable=False, index=True)
    direction = Column(String(10), nullable=False)  # BUY | SELL
    entry_price = Column(Numeric(18, 6), nullable=False)
    stop_loss = Column(Numeric(18, 6), nullable=False)
    take_profit = Column(Numeric(18, 6), nullable=False)
    confidence = Column(Numeric(5, 4), nullable=False, default=1.0)
    timeframe = Column(String(10), nullable=False, default="M15")
    status = Column(String(20), nullable=False, default="PENDING")  # PENDING, APPROVED, REJECTED, EXECUTED
    raw_payload = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    orders = relationship("OrderModel", back_populates="signal")


class OrderModel(Base):
    __tablename__ = "orders"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    signal_id = Column(String(36), ForeignKey("signals.id"), nullable=True)
    account_id = Column(String(64), nullable=False, index=True)
    idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    symbol = Column(String(32), nullable=False, index=True)
    side = Column(String(10), nullable=False)  # BUY | SELL
    order_type = Column(String(20), nullable=False, default="MARKET")
    requested_volume = Column(Numeric(10, 4), nullable=False)
    filled_volume = Column(Numeric(10, 4), nullable=False, default=0.0)
    stop_loss = Column(Numeric(18, 6), nullable=False)
    take_profit = Column(Numeric(18, 6), nullable=False)
    magic_number = Column(Integer, nullable=False, default=0)
    comment = Column(String(64), nullable=True)
    status = Column(String(30), nullable=False, default="CREATED", index=True)
    # Status lifecycle: CREATED -> VALIDATED -> RISK_APPROVED -> SENT -> ACKNOWLEDGED -> FILLED | REJECTED | CANCELLED | FAILED
    failure_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    signal = relationship("SignalModel", back_populates="orders")
    executions = relationship("ExecutionModel", back_populates="order")


class ExecutionModel(Base):
    __tablename__ = "executions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    order_id = Column(String(36), ForeignKey("orders.id"), nullable=False, index=True)
    ticket = Column(BigInteger, nullable=False, index=True)
    broker_order_id = Column(String(64), nullable=True)
    symbol = Column(String(32), nullable=False)
    side = Column(String(10), nullable=False)
    volume = Column(Numeric(10, 4), nullable=False)
    price = Column(Numeric(18, 6), nullable=False)
    commission = Column(Numeric(18, 4), nullable=False, default=0.0)
    swap = Column(Numeric(18, 4), nullable=False, default=0.0)
    executed_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    order = relationship("OrderModel", back_populates="executions")


class PositionModel(Base):
    __tablename__ = "positions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    account_id = Column(String(64), nullable=False, index=True)
    ticket = Column(BigInteger, unique=True, nullable=False, index=True)
    symbol = Column(String(32), nullable=False, index=True)
    side = Column(String(10), nullable=False)  # BUY | SELL
    volume = Column(Numeric(10, 4), nullable=False)
    open_price = Column(Numeric(18, 6), nullable=False)
    current_price = Column(Numeric(18, 6), nullable=False)
    stop_loss = Column(Numeric(18, 6), nullable=True)
    take_profit = Column(Numeric(18, 6), nullable=True)
    initial_stop_loss = Column(Numeric(18, 6), nullable=True)
    profit = Column(Numeric(18, 4), nullable=False, default=0.0)
    magic_number = Column(Integer, nullable=False, default=0)
    is_closed = Column(Boolean, nullable=False, default=False)
    opened_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    closed_at = Column(DateTime(timezone=True), nullable=True)


class RiskEventModel(Base):
    __tablename__ = "risk_events"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    rule_name = Column(String(64), nullable=False, index=True)
    severity = Column(String(20), nullable=False)  # INFO | WARNING | BREACH | CRITICAL
    description = Column(Text, nullable=False)
    context = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class SystemEventModel(Base):
    __tablename__ = "system_events"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    event_type = Column(String(64), nullable=False, index=True)
    description = Column(Text, nullable=False)
    context = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class AuditLogModel(Base):
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    entity_type = Column(String(64), nullable=False, index=True)
    entity_id = Column(String(64), nullable=False, index=True)
    action = Column(String(64), nullable=False)
    actor = Column(String(64), nullable=False)
    payload = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
