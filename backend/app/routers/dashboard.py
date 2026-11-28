from calendar import monthrange
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.deps import get_current_user
from app.models import Card, Notification, Transaction, User
from app.schemas import DashboardSummary, SpendingPoint
from app.services import tx_to_public

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def summary(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    cards = db.query(Card).filter(Card.user_id == user.id, Card.status != "closed").all()
    total_limit = sum((c.credit_limit for c in cards), Decimal("0"))
    current_balance = sum((c.current_balance for c in cards), Decimal("0"))
    available = sum((c.available_credit for c in cards), Decimal("0"))
    now = datetime.now(UTC)
    start = datetime(now.year, now.month, 1, tzinfo=UTC)
    end_day = monthrange(now.year, now.month)[1]
    end = datetime(now.year, now.month, end_day, 23, 59, 59, tzinfo=UTC)
    monthly = (
        db.query(func.coalesce(func.sum(Transaction.amount), 0))
        .filter(
            Transaction.user_id == user.id,
            Transaction.tx_type == "charge",
            Transaction.occurred_at >= start,
            Transaction.occurred_at <= end,
        )
        .scalar()
    )
    recent = (
        db.query(Transaction)
        .options(joinedload(Transaction.card))
        .filter(Transaction.user_id == user.id)
        .order_by(Transaction.occurred_at.desc())
        .limit(5)
        .all()
    )
    unread = db.query(Notification).filter(Notification.user_id == user.id, Notification.is_read.is_(False)).count()
    due = min((c.due_day for c in cards), default=None)
    util = float((current_balance / total_limit) * 100) if total_limit else 0.0
    return DashboardSummary(
        full_name=user.full_name,
        total_cards=len(cards),
        active_cards=sum(1 for c in cards if c.status == "active"),
        available_credit=available,
        total_limit=total_limit,
        current_balance=current_balance,
        monthly_spend=Decimal(str(monthly or 0)),
        utilization_percent=round(util, 2),
        upcoming_due_day=due,
        recent_transactions=[tx_to_public(t) for t in recent],
        unread_notifications=unread,
    )


@router.get("/analytics", response_model=list[SpendingPoint])
def analytics(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (
        db.query(Transaction.category, func.coalesce(func.sum(Transaction.amount), 0))
        .filter(Transaction.user_id == user.id, Transaction.tx_type == "charge")
        .group_by(Transaction.category)
        .all()
    )
    return [SpendingPoint(category=r[0], total=Decimal(str(r[1]))) for r in rows]
