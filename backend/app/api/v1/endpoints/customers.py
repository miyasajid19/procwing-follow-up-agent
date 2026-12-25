from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_db
from app.models import Customer
from app.schemas.api import CustomerDetail, CustomerRead, InvoiceBrief, Page

router = APIRouter()


@router.get("", response_model=Page[CustomerRead])
def list_customers(
    q: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    statement = select(Customer)
    count_statement = select(func.count()).select_from(Customer)
    if q:
        pattern = f"%{q.strip()}%"
        condition = or_(
            Customer.name.ilike(pattern),
            Customer.contact_name.ilike(pattern),
            Customer.contact_email.ilike(pattern),
        )
        statement = statement.where(condition)
        count_statement = count_statement.where(condition)
    total = int(db.scalar(count_statement) or 0)
    items = db.scalars(
        statement.order_by(Customer.name)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page[CustomerRead](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=(total + page_size - 1) // page_size,
    )


@router.get("/{customer_id}", response_model=CustomerDetail)
def get_customer(customer_id: int, db: Session = Depends(get_db)):
    customer = db.scalar(
        select(Customer)
        .options(selectinload(Customer.invoices))
        .where(Customer.id == customer_id)
    )
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return CustomerDetail(
        **CustomerRead.model_validate(customer).model_dump(),
        invoices=[
            InvoiceBrief.model_validate(invoice) for invoice in customer.invoices
        ],
    )
