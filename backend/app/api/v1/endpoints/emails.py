from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db
from app.models import OutboundEmail
from app.schemas.api import OutboundEmailRead, Page

router = APIRouter()


@router.get("", response_model=Page[OutboundEmailRead])
def list_outbound_emails(
    invoice_id: int | None = Query(default=None, ge=1),
    status: str | None = Query(default="simulated", max_length=30),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    statement = select(OutboundEmail).options(joinedload(OutboundEmail.invoice))
    count_statement = select(func.count()).select_from(OutboundEmail)
    conditions = []
    if invoice_id:
        conditions.append(OutboundEmail.invoice_id == invoice_id)
    if status:
        conditions.append(OutboundEmail.status == status)
    if conditions:
        statement = statement.where(*conditions)
        count_statement = count_statement.where(*conditions)
    total = int(db.scalar(count_statement) or 0)
    items = (
        db.scalars(
            statement.order_by(OutboundEmail.created_at.desc(), OutboundEmail.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return Page[OutboundEmailRead](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=(total + page_size - 1) // page_size,
    )
