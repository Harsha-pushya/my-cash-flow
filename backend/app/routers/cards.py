from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import client_ip, get_current_user
from app.models import Card, User
from app.schemas import CardCreate, CardPublic, CardUpdate
from app.services import audit, card_to_public, create_card_record, notify

router = APIRouter(prefix="/cards", tags=["cards"])


def _owned_card(db: Session, user: User, card_id: UUID) -> Card:
    card = db.query(Card).filter(Card.id == card_id, Card.user_id == user.id).first()
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")
    return card


@router.get("", response_model=list[CardPublic])
def list_cards(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    cards = db.query(Card).filter(Card.user_id == user.id, Card.status != "closed").order_by(Card.created_at.desc()).all()
    return [card_to_public(c) for c in cards]


@router.post("", response_model=CardPublic, status_code=status.HTTP_201_CREATED)
async def add_card(
    payload: CardCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        card = create_card_record(db, user, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit(db, user.id, "card_add", client_ip(request), request.headers.get("user-agent"), {"last4": card.last4})
    await notify(db, user, "Card added", f"{card.brand.title()} •••• {card.last4} is in your vault.", "success")
    db.commit()
    db.refresh(card)
    return card_to_public(card)


@router.get("/{card_id}", response_model=CardPublic)
def get_card(card_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return card_to_public(_owned_card(db, user, card_id))


@router.patch("/{card_id}", response_model=CardPublic)
def update_card(
    card_id: UUID,
    payload: CardUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    card = _owned_card(db, user, card_id)
    if payload.nickname is not None:
        card.nickname = payload.nickname
    if payload.credit_limit is not None:
        if payload.credit_limit < card.current_balance:
            raise HTTPException(status_code=400, detail="Limit cannot be below current balance")
        card.credit_limit = payload.credit_limit
    if payload.due_day is not None:
        card.due_day = payload.due_day
    if payload.status is not None:
        card.status = payload.status
    audit(db, user.id, "card_update", client_ip(request), request.headers.get("user-agent"), {"card_id": str(card.id)})
    db.commit()
    db.refresh(card)
    return card_to_public(card)


@router.post("/{card_id}/freeze", response_model=CardPublic)
async def freeze_card(
    card_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    card = _owned_card(db, user, card_id)
    card.status = "frozen" if card.status == "active" else "active"
    await notify(db, user, "Card status changed", f"•••• {card.last4} is now {card.status}.", "warning")
    audit(db, user.id, "card_freeze_toggle", client_ip(request), request.headers.get("user-agent"), {"status": card.status})
    db.commit()
    db.refresh(card)
    return card_to_public(card)


@router.delete("/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
def close_card(
    card_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    card = _owned_card(db, user, card_id)
    if card.current_balance and card.current_balance > 0:
        raise HTTPException(status_code=400, detail="Pay the remaining balance before closing this card")
    card.status = "closed"
    audit(db, user.id, "card_close", client_ip(request), request.headers.get("user-agent"), {"last4": card.last4})
    db.commit()
    return None
