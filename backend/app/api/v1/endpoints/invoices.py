from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db
from app.models import Customer, Invoice
from app.schemas.api import InvoiceRead, Page

router = APIRouter()


@router.get("", response_model=Page[InvoiceRead])
def list_invoices(
    q: str | None = Query(default=None, max_length=200),
    status: str | None = Query(default=None, max_length=40),
    chasing_status: str | None = Query(default=None, max_length=30),
    review_required: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    statement = select(Invoice).options(joinedload(Invoice.customer)).join(Customer)
    count_statement = select(func.count()).select_from(Invoice).join(Customer)
    conditions = []
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(
            or_(Invoice.invoice_no.ilike(pattern), Customer.name.ilike(pattern))
        )
    if status:
        conditions.append(Invoice.status == status)
    if chasing_status:
        conditions.append(Invoice.chasing_status == chasing_status)
    if review_required is not None:
        conditions.append(Invoice.human_review_required.is_(review_required))
    if conditions:
        statement = statement.where(*conditions)
        count_statement = count_statement.where(*conditions)
    total = int(db.scalar(count_statement) or 0)
    items = (
        db.scalars(
            statement.order_by(Invoice.due_date, Invoice.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return Page[InvoiceRead](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=(total + page_size - 1) // page_size,
    )


@router.get("/{invoice_id}", response_model=InvoiceRead)
def get_invoice(invoice_id: int, db: Session = Depends(get_db)):
    invoice = db.scalar(
        select(Invoice)
        .options(joinedload(Invoice.customer))
        .where(Invoice.id == invoice_id)
    )
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return invoice
