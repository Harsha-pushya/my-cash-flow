from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.crypto import (
    detect_brand,
    encrypt_pan,
    expiry_valid,
    format_expiry,
    luhn_ok,
    mask_pan,
    normalize_pan,
    pan_hash,
    receipt_signature,
)
from app.crypto import CVV_RE
from app.models import AuditLog, Card, Notification, Payment, Transaction, User
from app.schemas import CardPublic, TransactionPublic
from app.ws import hub


def audit(db: Session, user_id: UUID | None, action: str, ip: str | None, ua: str | None, meta: dict | None = None) -> None:
    db.add(AuditLog(user_id=user_id, action=action, ip_address=ip, user_agent=(ua or "")[:255], meta=meta))


async def notify(db: Session, user: User, title: str, body: str, kind: str = "info") -> Notification:
    item = Notification(user_id=user.id, title=title, body=body, kind=kind)
    db.add(item)
    db.flush()
    await hub.push(
        user.id,
        {
            "event": "notification",
            "title": title,
            "body": body,
            "kind": kind,
            "id": str(item.id),
        },
    )
    return item


def parse_expiry(raw: str) -> tuple[int, int]:
    text = (raw or "").strip()
    if "-" in text:
        parts = text.split("-")
        if len(parts) >= 2 and len(parts[0]) == 4:
            year, month = int(parts[0]), int(parts[1])
            return month, year
        month, year = int(parts[0]), int(parts[1])
        if year < 100:
            year += 2000
        return month, year
    if "/" in text:
        month_s, year_s = text.split("/", 1)
        month, year = int(month_s), int(year_s)
        if year < 100:
            year += 2000
        return month, year
    raise ValueError("Expiry must be MM/YY or YYYY-MM-DD")


def card_to_public(card: Card) -> CardPublic:
    return CardPublic(
        id=card.id,
        holder_name=card.holder_name,
        nickname=card.nickname,
        brand=card.brand,
        last4=card.last4,
        masked_number=mask_pan(card.last4),
        expiry=format_expiry(card.expiry_month, card.expiry_year),
        credit_limit=card.credit_limit,
        current_balance=card.current_balance,
        available_credit=card.available_credit,
        statement_balance=card.statement_balance,
        due_day=card.due_day,
        status=card.status,
        created_at=card.created_at,
    )


def tx_to_public(tx: Transaction) -> TransactionPublic:
    return TransactionPublic(
        id=tx.id,
        card_id=tx.card_id,
        amount=tx.amount,
        tx_type=tx.tx_type,
        category=tx.category,
        merchant=tx.merchant,
        description=tx.description,
        status=tx.status,
        reference=tx.reference,
        occurred_at=tx.occurred_at,
        last4=tx.card.last4 if tx.card else None,
    )


def create_card_record(db: Session, user: User, data) -> Card:
    pan = normalize_pan(data.number)
    if not luhn_ok(pan):
        raise ValueError("Invalid card number")
    if not CVV_RE.fullmatch(data.cvv or ""):
        raise ValueError("Invalid CVV")
    month, year = parse_expiry(data.expiry)
    if not expiry_valid(month, year):
        raise ValueError("Card is expired")
    digest = pan_hash(pan)
    existing = db.query(Card).filter(Card.user_id == user.id, Card.pan_hash == digest).one_or_none()
    if existing:
        raise ValueError("This card is already in your vault")
    card = Card(
        user_id=user.id,
        holder_name=data.holder_name.strip().upper(),
        nickname=data.nickname,
        brand=detect_brand(pan),
        last4=pan[-4:],
        pan_encrypted=encrypt_pan(pan),
        pan_hash=digest,
        expiry_month=month,
        expiry_year=year,
        credit_limit=data.credit_limit or Decimal("250000.00"),
        due_day=data.due_day or 15,
        status="active",
    )
    db.add(card)
    db.flush()
    return card


def apply_balance_change(card: Card, amount: Decimal, tx_type: str) -> None:
    if tx_type in {"charge", "fee", "interest"}:
        card.current_balance = (card.current_balance or Decimal("0")) + amount
        card.statement_balance = (card.statement_balance or Decimal("0")) + amount
        if card.current_balance > card.credit_limit:
            raise ValueError("Insufficient available credit")
    elif tx_type in {"payment", "refund", "credit"}:
        card.current_balance = max(Decimal("0"), (card.current_balance or Decimal("0")) - amount)
        card.statement_balance = max(Decimal("0"), (card.statement_balance or Decimal("0")) - amount)


async def record_transaction(
    db: Session,
    user: User,
    card: Card | None,
    amount: Decimal,
    tx_type: str,
    merchant: str,
    category: str,
    description: str | None,
    occurred_at: datetime | None,
) -> Transaction:
    if card and card.status != "active" and tx_type == "charge":
        raise ValueError("This card is frozen or closed")
    if card:
        apply_balance_change(card, amount, tx_type)
    tx = Transaction(
        user_id=user.id,
        card_id=card.id if card else None,
        amount=amount,
        tx_type=tx_type,
        category=category or "other",
        merchant=merchant.strip()[:160],
        description=(description or "")[:255] or None,
        status="posted",
        reference=f"TXN-{uuid4().hex[:12].upper()}",
        occurred_at=occurred_at or datetime.now(UTC),
    )
    db.add(tx)
    db.flush()
    await hub.push(
        user.id,
        {
            "event": "transaction",
            "id": str(tx.id),
            "merchant": tx.merchant,
            "amount": str(tx.amount),
            "tx_type": tx.tx_type,
            "reference": tx.reference,
        },
    )
    return tx


async def process_payment(db: Session, user: User, card: Card | None, amount: Decimal) -> Payment:
    if amount <= 0:
        raise ValueError("Amount must be positive")
    if card and amount > (card.current_balance + Decimal("0.01")):
        raise ValueError("Payment exceeds current card balance")
    tx = await record_transaction(
        db,
        user,
        card,
        amount,
        "payment",
        "CardFlow Bill Pay",
        "bills",
        "Credit card payment",
        datetime.now(UTC),
    )
    now = datetime.now(UTC)
    receipt_number = f"CF-{now.strftime('%Y%m%d')}-{uuid4().hex[:8].upper()}"
    payment = Payment(
        user_id=user.id,
        card_id=card.id if card else None,
        amount=amount,
        status="completed",
        method="internal_gateway",
        receipt_number=receipt_number,
        receipt_hmac=receipt_signature(receipt_number, f"{amount:.2f}", str(user.id)),
        gateway_ref=tx.reference,
    )
    db.add(payment)
    db.flush()
    await notify(db, user, "Payment successful", f"Paid ₹{amount} — receipt {receipt_number}", "success")
    await hub.push(
        user.id,
        {
            "event": "payment",
            "receipt_number": receipt_number,
            "amount": str(amount),
            "id": str(payment.id),
        },
    )
    return payment
