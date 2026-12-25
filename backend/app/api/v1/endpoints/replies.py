from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db
from app.models import CustomerReply, Invoice
from app.schemas.api import Page, ReplyRead

router = APIRouter()


@router.get("", response_model=Page[ReplyRead])
def list_replies(
    processing_status: str | None = Query(default=None, max_length=30),
    intent: str | None = Query(default=None, max_length=40),
    invoice_id: int | None = Query(default=None, ge=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    statement = select(CustomerReply).options(
        joinedload(CustomerReply.invoice).joinedload(Invoice.customer)
    )
    count_statement = select(func.count()).select_from(CustomerReply)
    conditions = []
    if processing_status:
        conditions.append(CustomerReply.processing_status == processing_status)
    if intent:
        conditions.append(CustomerReply.intent == intent)
    if invoice_id:
        conditions.append(CustomerReply.invoice_id == invoice_id)
    if conditions:
        statement = statement.where(*conditions)
        count_statement = count_statement.where(*conditions)
    total = int(db.scalar(count_statement) or 0)
    items = (
        db.scalars(
            statement.order_by(
                CustomerReply.received_at.desc(), CustomerReply.id.desc()
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return Page[ReplyRead](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=(total + page_size - 1) // page_size,
    )


@router.get("/{reply_id}", response_model=ReplyRead)
def get_reply(reply_id: int, db: Session = Depends(get_db)):
    reply = db.scalar(
        select(CustomerReply)
        .options(joinedload(CustomerReply.invoice).joinedload(Invoice.customer))
        .where(CustomerReply.id == reply_id)
    )
    if reply is None:
        raise HTTPException(status_code=404, detail="Customer reply not found")
    return reply
