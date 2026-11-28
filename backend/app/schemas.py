from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Message(BaseModel):
    detail: str


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    phone: str | None = Field(default=None, max_length=20)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    email: EmailStr
    phone: str | None
    is_premium: bool
    created_at: datetime
    last_login_at: datetime | None


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=20)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=128)


class CardCreate(BaseModel):
    holder_name: str = Field(min_length=2, max_length=120)
    number: str = Field(min_length=13, max_length=23)
    expiry: str = Field(min_length=5, max_length=10, description="MM/YY or YYYY-MM-DD")
    cvv: str = Field(min_length=3, max_length=4)
    nickname: str | None = Field(default=None, max_length=60)
    credit_limit: Decimal | None = Field(default=None, ge=1000, le=10_000_000)
    due_day: int | None = Field(default=15, ge=1, le=28)


class CardUpdate(BaseModel):
    nickname: str | None = Field(default=None, max_length=60)
    credit_limit: Decimal | None = Field(default=None, ge=1000, le=10_000_000)
    due_day: int | None = Field(default=None, ge=1, le=28)
    status: str | None = Field(default=None, pattern="^(active|frozen|closed)$")


class CardPublic(BaseModel):
    id: UUID
    holder_name: str
    nickname: str | None
    brand: str
    last4: str
    masked_number: str
    expiry: str
    credit_limit: Decimal
    current_balance: Decimal
    available_credit: Decimal
    statement_balance: Decimal
    due_day: int
    status: str
    created_at: datetime


class TransactionCreate(BaseModel):
    card_id: UUID | None = None
    amount: Decimal = Field(gt=0, le=5_000_000)
    merchant: str = Field(min_length=1, max_length=160)
    category: str = Field(default="other", max_length=40)
    description: str | None = Field(default=None, max_length=255)
    occurred_at: datetime | None = None


class TransactionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    card_id: UUID | None
    amount: Decimal
    tx_type: str
    category: str
    merchant: str
    description: str | None
    status: str
    reference: str
    occurred_at: datetime
    last4: str | None = None


class PaymentCreate(BaseModel):
    card_id: UUID | None = None
    amount: Decimal = Field(gt=0, le=5_000_000)


class PaymentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    card_id: UUID | None
    amount: Decimal
    status: str
    method: str
    receipt_number: str
    gateway_ref: str
    created_at: datetime
    receipt_hmac: str
    payer_name: str | None = None
    last4: str | None = None


class NotificationPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    body: str
    kind: str
    is_read: bool
    created_at: datetime


class DashboardSummary(BaseModel):
    full_name: str
    total_cards: int
    active_cards: int
    available_credit: Decimal
    total_limit: Decimal
    current_balance: Decimal
    monthly_spend: Decimal
    utilization_percent: float
    upcoming_due_day: int | None
    recent_transactions: list[TransactionPublic]
    unread_notifications: int


class SpendingPoint(BaseModel):
    category: str
    total: Decimal
