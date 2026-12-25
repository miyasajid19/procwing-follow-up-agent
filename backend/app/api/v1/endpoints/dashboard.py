from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import Customer, CustomerReply, Invoice, OutboundEmail
from app.schemas.api import DashboardSummary

router = APIRouter()


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummary:
    """Return current operational KPIs for the dashboard."""

    def count(model, *criteria) -> int:
        statement = select(func.count()).select_from(model)
        if criteria:
            statement = statement.where(*criteria)
        return int(db.scalar(statement) or 0)

    return DashboardSummary(
        total_invoices=count(Invoice),
        overdue_invoices=count(Invoice, Invoice.status == "overdue"),
        active_chases=count(Invoice, Invoice.chasing_status == "active"),
        promised_invoices=count(Invoice, Invoice.chasing_status == "promised"),
        awaiting_confirmation=count(
            Invoice, Invoice.chasing_status == "awaiting_confirmation"
        ),
        needs_attention=count(Invoice, Invoice.chasing_status == "needs_attention"),
        human_review_required=count(Invoice, Invoice.human_review_required.is_(True)),
        total_customers=count(Customer),
        replies_pending=count(
            CustomerReply, CustomerReply.processing_status == "pending"
        ),
        replies_processed=count(
            CustomerReply, CustomerReply.processing_status == "processed"
        ),
        replies_failed=count(
            CustomerReply, CustomerReply.processing_status == "failed"
        ),
        simulated_emails=count(OutboundEmail, OutboundEmail.status == "simulated"),
    )
