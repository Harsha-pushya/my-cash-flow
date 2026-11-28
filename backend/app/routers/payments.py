from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.deps import client_ip, get_current_user
from app.models import Card, Payment, User
from app.schemas import PaymentCreate, PaymentPublic
from app.services import audit, process_payment

router = APIRouter(prefix="/payments", tags=["payments"])


def _to_public(p: Payment, name: str) -> PaymentPublic:
    return PaymentPublic(
        id=p.id,
        card_id=p.card_id,
        amount=p.amount,
        status=p.status,
        method=p.method,
        receipt_number=p.receipt_number,
        gateway_ref=p.gateway_ref,
        created_at=p.created_at,
        receipt_hmac=p.receipt_hmac,
        payer_name=name,
        last4=p.card.last4 if p.card else None,
    )


@router.get("", response_model=list[PaymentPublic])
def list_payments(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (
        db.query(Payment)
        .options(joinedload(Payment.card))
        .filter(Payment.user_id == user.id)
        .order_by(Payment.created_at.desc())
        .limit(50)
        .all()
    )
    return [_to_public(p, user.full_name) for p in rows]


@router.post("", response_model=PaymentPublic, status_code=201)
async def pay_bill(
    payload: PaymentCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    card = None
    if payload.card_id:
        card = db.query(Card).filter(Card.id == payload.card_id, Card.user_id == user.id).first()
        if not card:
            raise HTTPException(status_code=404, detail="Card not found")
    else:
        card = (
            db.query(Card)
            .filter(Card.user_id == user.id, Card.status == "active")
            .order_by(Card.current_balance.desc())
            .first()
        )
    try:
        payment = await process_payment(db, user, card, payload.amount)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit(db, user.id, "payment", client_ip(request), request.headers.get("user-agent"), {"receipt": payment.receipt_number})
    db.commit()
    db.refresh(payment)
    if payment.card_id:
        payment.card = db.get(Card, payment.card_id)
    return _to_public(payment, user.full_name)


@router.get("/{payment_id}", response_model=PaymentPublic)
def get_receipt(payment_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    payment = (
        db.query(Payment)
        .options(joinedload(Payment.card))
        .filter(Payment.id == payment_id, Payment.user_id == user.id)
        .first()
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Receipt not found")
    return _to_public(payment, user.full_name)
