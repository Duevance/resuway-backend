"""Additive commercial, AI, notification and operations models."""
import uuid
from sqlalchemy import String, Text, Boolean, DateTime, ForeignKey, Integer, Float, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column
from app.database.base import Base
from app.models.entities import GUID, JSONType, TimestampMixin, uid, now

class Plan(TimestampMixin, Base):
    __tablename__="plans"
    code: Mapped[str]=mapped_column(String(60), unique=True, index=True)
    name: Mapped[str]=mapped_column(String(120))
    description: Mapped[str|None]=mapped_column(Text)
    active: Mapped[bool]=mapped_column(Boolean, default=True)
    metadata_json: Mapped[dict]=mapped_column(JSONType, default=dict)

class PlanPrice(TimestampMixin, Base):
    __tablename__="plan_prices"
    plan_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("plans.id"), index=True)
    currency: Mapped[str]=mapped_column(String(3))
    amount_minor: Mapped[int]=mapped_column(Integer)
    interval: Mapped[str]=mapped_column(String(20), default="one_time")
    provider_price_id: Mapped[str|None]=mapped_column(String(180))
    active: Mapped[bool]=mapped_column(Boolean, default=True)

class Entitlement(TimestampMixin, Base):
    __tablename__="entitlements"
    user_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("users.id"), index=True)
    plan_id: Mapped[uuid.UUID|None]=mapped_column(ForeignKey("plans.id"))
    feature: Mapped[str]=mapped_column(String(100), index=True)
    source_type: Mapped[str]=mapped_column(String(30))
    source_id: Mapped[str]=mapped_column(String(100))
    quantity: Mapped[int]=mapped_column(Integer, default=1)
    starts_at: Mapped[object]=mapped_column(DateTime(timezone=True))
    expires_at: Mapped[object|None]=mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[object|None]=mapped_column(DateTime(timezone=True))
    __table_args__=(UniqueConstraint("user_id","feature","source_type","source_id",name="uq_entitlement_source"),)

class UsageRecord(TimestampMixin, Base):
    __tablename__="usage_records"
    user_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("users.id"), index=True)
    feature: Mapped[str]=mapped_column(String(100), index=True)
    quantity: Mapped[int]=mapped_column(Integer, default=1)
    period_key: Mapped[str]=mapped_column(String(20), index=True)
    idempotency_key: Mapped[str]=mapped_column(String(160), unique=True)
    details: Mapped[dict]=mapped_column(JSONType, default=dict)

class Order(TimestampMixin, Base):
    __tablename__="billing_orders"
    user_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("users.id"), index=True)
    plan_price_id: Mapped[uuid.UUID|None]=mapped_column(ForeignKey("plan_prices.id"))
    provider: Mapped[str]=mapped_column(String(30), default="razorpay")
    provider_order_id: Mapped[str|None]=mapped_column(String(120), unique=True)
    amount_minor: Mapped[int]=mapped_column(Integer)
    currency: Mapped[str]=mapped_column(String(3))
    status: Mapped[str]=mapped_column(String(30), default="created", index=True)
    idempotency_key: Mapped[str]=mapped_column(String(160), unique=True)
    metadata_json: Mapped[dict]=mapped_column(JSONType, default=dict)

class Payment(TimestampMixin, Base):
    __tablename__="payments"
    order_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("billing_orders.id"), index=True)
    user_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("users.id"), index=True)
    provider_payment_id: Mapped[str]=mapped_column(String(120), unique=True)
    amount_minor: Mapped[int]=mapped_column(Integer)
    currency: Mapped[str]=mapped_column(String(3))
    status: Mapped[str]=mapped_column(String(30), index=True)
    captured_at: Mapped[object|None]=mapped_column(DateTime(timezone=True))
    provider_payload: Mapped[dict]=mapped_column(JSONType, default=dict)

class Subscription(TimestampMixin, Base):
    __tablename__="subscriptions"
    user_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("users.id"), index=True)
    plan_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("plans.id"))
    provider_subscription_id: Mapped[str]=mapped_column(String(120), unique=True)
    status: Mapped[str]=mapped_column(String(30), index=True)
    current_period_end: Mapped[object|None]=mapped_column(DateTime(timezone=True))
    cancel_at_period_end: Mapped[bool]=mapped_column(Boolean, default=False)
    metadata_json: Mapped[dict]=mapped_column(JSONType, default=dict)

class Refund(TimestampMixin, Base):
    __tablename__="refunds"
    payment_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("payments.id"), index=True)
    provider_refund_id: Mapped[str|None]=mapped_column(String(120), unique=True)
    amount_minor: Mapped[int]=mapped_column(Integer)
    status: Mapped[str]=mapped_column(String(30), index=True)
    idempotency_key: Mapped[str]=mapped_column(String(160), unique=True)

class LedgerEntry(TimestampMixin, Base):
    __tablename__="ledger_entries"
    user_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("users.id"), index=True)
    transaction_type: Mapped[str]=mapped_column(String(40))
    reference_type: Mapped[str]=mapped_column(String(40))
    reference_id: Mapped[str]=mapped_column(String(120))
    currency: Mapped[str]=mapped_column(String(3))
    amount_minor: Mapped[int]=mapped_column(Integer)
    direction: Mapped[str]=mapped_column(String(10))
    idempotency_key: Mapped[str]=mapped_column(String(180), unique=True)
    details: Mapped[dict]=mapped_column(JSONType, default=dict)

class WebhookEvent(TimestampMixin, Base):
    __tablename__="webhook_events"
    provider: Mapped[str]=mapped_column(String(30))
    event_id: Mapped[str]=mapped_column(String(160))
    event_type: Mapped[str]=mapped_column(String(100))
    payload: Mapped[dict]=mapped_column(JSONType)
    status: Mapped[str]=mapped_column(String(30), default="received")
    processed_at: Mapped[object|None]=mapped_column(DateTime(timezone=True))
    __table_args__=(UniqueConstraint("provider","event_id",name="uq_webhook_provider_event"),)

class AIUsage(TimestampMixin, Base):
    __tablename__="ai_usage"
    user_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("users.id"), index=True)
    provider: Mapped[str]=mapped_column(String(60))
    model: Mapped[str]=mapped_column(String(120))
    feature: Mapped[str]=mapped_column(String(100))
    input_tokens: Mapped[int]=mapped_column(Integer, default=0)
    output_tokens: Mapped[int]=mapped_column(Integer, default=0)
    estimated_cost: Mapped[float]=mapped_column(Float, default=0)
    status: Mapped[str]=mapped_column(String(30))
    request_id: Mapped[str]=mapped_column(String(120), unique=True)

class AIProviderConfig(TimestampMixin, Base):
    __tablename__="ai_provider_configs"
    provider: Mapped[str]=mapped_column(String(60), unique=True)
    enabled: Mapped[bool]=mapped_column(Boolean, default=False)
    default_model: Mapped[str|None]=mapped_column(String(120))
    public_metadata: Mapped[dict]=mapped_column(JSONType, default=dict)

class BackgroundTask(TimestampMixin, Base):
    __tablename__="background_tasks"
    task_id: Mapped[str]=mapped_column(String(120), unique=True)
    task_name: Mapped[str]=mapped_column(String(120))
    status: Mapped[str]=mapped_column(String(30), index=True)
    attempts: Mapped[int]=mapped_column(Integer, default=0)
    error_summary: Mapped[str|None]=mapped_column(Text)

class EmailDelivery(TimestampMixin, Base):
    __tablename__="email_deliveries"
    idempotency_key: Mapped[str]=mapped_column(String(180), unique=True)
    recipient: Mapped[str]=mapped_column(String(320))
    template: Mapped[str]=mapped_column(String(100))
    provider_message_id: Mapped[str|None]=mapped_column(String(120))
    status: Mapped[str]=mapped_column(String(30), index=True)
    error_summary: Mapped[str|None]=mapped_column(Text)

class AdminAuditEvent(TimestampMixin, Base):
    __tablename__="admin_audit_events"
    admin_user_id: Mapped[uuid.UUID]=mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str]=mapped_column(String(100))
    target_type: Mapped[str]=mapped_column(String(80))
    target_id: Mapped[str|None]=mapped_column(String(120))
    details: Mapped[dict]=mapped_column(JSONType, default=dict)

class SecurityEvent(TimestampMixin, Base):
    __tablename__="security_events"
    user_id: Mapped[uuid.UUID|None]=mapped_column(ForeignKey("users.id"), index=True)
    event_type: Mapped[str]=mapped_column(String(100), index=True)
    severity: Mapped[str]=mapped_column(String(20), default="info")
    details: Mapped[dict]=mapped_column(JSONType, default=dict)
