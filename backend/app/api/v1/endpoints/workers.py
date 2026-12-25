from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import CustomerReply, Invoice
from app.schemas.api import WorkerRunRequest, WorkerRunResponse, WorkerStatus
from app.services.followup_worker import preview_worker_run, run_worker_once
from app.services.reply_processor import process_replies

router = APIRouter()


@router.get("/status", response_model=WorkerStatus)
def worker_status(db: Session = Depends(get_db)) -> WorkerStatus:
    now = datetime.now(UTC)

    def count(model, *criteria) -> int:
        statement = select(func.count()).select_from(model)
        if criteria:
            statement = statement.where(*criteria)
        return int(db.scalar(statement) or 0)

    return WorkerStatus(
        pending_replies=count(
            CustomerReply, CustomerReply.processing_status == "pending"
        ),
        failed_replies=count(
            CustomerReply, CustomerReply.processing_status == "failed"
        ),
        processed_replies=count(
            CustomerReply, CustomerReply.processing_status == "processed"
        ),
        active_invoices=count(Invoice, Invoice.chasing_status == "active"),
        due_followups=count(
            Invoice,
            Invoice.chasing_status == "active",
            Invoice.next_action_at.is_not(None),
            Invoice.next_action_at <= now,
        ),
        human_review_required=count(Invoice, Invoice.human_review_required.is_(True)),
    )


@router.post("/followups/preview", response_model=WorkerRunResponse)
def preview_followups():
    """Read-only preview; does not modify invoices or create email records."""
    return WorkerRunResponse(worker="followup", result=preview_worker_run().to_dict())


@router.post("/followups/run-once", response_model=WorkerRunResponse)
def run_followups_once():
    """Run one follow-up cycle. Outbound messages remain simulated records only."""
    return WorkerRunResponse(worker="followup", result=run_worker_once().to_dict())


@router.post("/decision-maker/run-once", response_model=WorkerRunResponse)
def run_decision_maker_once(payload: WorkerRunRequest):
    """Process a bounded batch of replies; model calls may take time."""
    result = process_replies(
        limit=payload.batch_size,
        retry_failed=payload.retry_failed,
    )
    return WorkerRunResponse(worker="decision_maker", result=result.to_dict())
