from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.deps import client_ip, get_current_user
from app.models import Card, Transaction, User
from app.schemas import TransactionCreate, TransactionPublic
from app.services import audit, record_transaction, tx_to_public

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("", response_model=list[TransactionPublic])
def list_transactions(
    limit: int = Query(default=50, ge=1, le=200),
    card_id: UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = (
        db.query(Transaction)
        .options(joinedload(Transaction.card))
        .filter(Transaction.user_id == user.id)
    )
    if card_id:
        q = q.filter(Transaction.card_id == card_id)
    rows = q.order_by(Transaction.occurred_at.desc()).limit(limit).all()
    return [tx_to_public(r) for r in rows]


@router.post("", response_model=TransactionPublic, status_code=201)
async def create_transaction(
    payload: TransactionCreate,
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
            .order_by(Card.created_at.desc())
            .first()
        )
    try:
        tx = await record_transaction(
            db,
            user,
            card,
            payload.amount,
            "charge",
            payload.merchant,
            payload.category,
            payload.description,
            payload.occurred_at or datetime.now(UTC),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit(db, user.id, "transaction_create", client_ip(request), request.headers.get("user-agent"), {"ref": tx.reference})
    db.commit()
    db.refresh(tx)
    if tx.card_id:
        tx.card = db.get(Card, tx.card_id)
    return tx_to_public(tx)
