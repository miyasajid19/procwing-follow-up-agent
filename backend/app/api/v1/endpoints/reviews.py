"""Human decision endpoints for invoices handed to the workspace."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_db
from app.models import Customer, Invoice
from app.schemas.api import InvoiceRead, Page, ReviewActionRequest, ReviewActionResponse
from app.services.audit import record_audit_event

router = APIRouter()


def _snapshot(invoice: Invoice) -> dict:
    return {
        "status": invoice.status,
        "chasing_status": invoice.chasing_status,
        "chase_started_at": invoice.chase_started_at.isoformat()
        if invoice.chase_started_at
        else None,
        "current_stage": invoice.current_stage,
        "next_action_at": invoice.next_action_at.isoformat()
        if invoice.next_action_at
        else None,
        "promised_payment_date": invoice.promised_payment_date.isoformat()
        if invoice.promised_payment_date
        else None,
        "promised_amount": str(invoice.promised_amount)
        if invoice.promised_amount is not None
        else None,
        "dispute_reason": invoice.dispute_reason,
        "human_review_required": invoice.human_review_required,
        "human_review_reason": invoice.human_review_reason,
    }


def _restart_chasing(invoice: Invoice, now: datetime) -> None:
    """Start a genuinely new Day 0 / Day 3 / Day 7 cycle."""
    if invoice.customer.contact_opt_out:
        raise HTTPException(
            status_code=409,
            detail="Customer has opted out; outbound chasing cannot be resumed.",
        )
    if invoice.status != "overdue":
        raise HTTPException(
            status_code=409, detail="Only overdue invoices can resume chasing."
        )

    invoice.chasing_status = "active"
    invoice.chase_started_at = now
    invoice.current_stage = 1
    invoice.next_action_at = now
    invoice.promised_payment_date = None
    invoice.promised_amount = None
    invoice.dispute_reason = None
    invoice.human_review_required = False
    invoice.human_review_reason = None


@router.get("", response_model=Page[InvoiceRead])
def list_review_queue(
    q: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    statement = (
        select(Invoice)
        .options(joinedload(Invoice.customer))
        .join(Customer)
        .where(Invoice.human_review_required.is_(True))
    )
    count_statement = (
        select(func.count())
        .select_from(Invoice)
        .where(Invoice.human_review_required.is_(True))
    )
    if q:
        pattern = f"%{q.strip()}%"
        condition = Invoice.invoice_no.ilike(pattern) | Customer.name.ilike(pattern)
        statement = statement.where(condition)
        count_statement = count_statement.join(Customer).where(condition)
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


@router.post("/{invoice_id}/actions", response_model=ReviewActionResponse)
def apply_human_review_action(
    invoice_id: int,
    payload: ReviewActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    operator_name: str = Header(default="assessment-operator", alias="X-Operator-Name"),
):
    """Apply a reason-appropriate human decision and atomically write its audit event."""
    invoice = db.scalar(
        select(Invoice)
        .options(joinedload(Invoice.customer))
        .where(Invoice.id == invoice_id)
        .with_for_update(of=Invoice)
    )
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if not invoice.human_review_required:
        raise HTTPException(
            status_code=409, detail="Invoice is not awaiting human review"
        )

    actor = operator_name.strip()
    if not actor:
        raise HTTPException(status_code=422, detail="Operator label cannot be empty")

    before = _snapshot(invoice)
    now = datetime.now(UTC)
    action = payload.action
    reason = invoice.human_review_reason

    if action == "confirm_payment":
        if reason != "customer_claims_payment":
            raise HTTPException(
                status_code=409,
                detail="Payment can only be confirmed after a customer payment claim.",
            )
        if invoice.status != "overdue":
            raise HTTPException(
                status_code=409,
                detail="Only overdue invoices can be confirmed as paid.",
            )
        invoice.status = "paid"
        invoice.chasing_status = "completed"
        invoice.next_action_at = None
        invoice.promised_payment_date = None
        invoice.promised_amount = None
        invoice.human_review_required = False
        invoice.human_review_reason = None
        message = "Payment confirmed; invoice marked as paid and chasing stopped."

    elif action == "mark_payment_not_received":
        if reason != "customer_claims_payment":
            raise HTTPException(
                status_code=409,
                detail="This action is only valid for a customer payment claim.",
            )
        _restart_chasing(invoice, now)
        message = "Payment was not received; a fresh Day 0 follow-up cycle has started."

    elif action == "approve_extension":
        if reason != "payment_extension_request":
            raise HTTPException(
                status_code=409,
                detail="This invoice is not awaiting extension approval.",
            )
        invoice.promised_payment_date = payload.extension_date
        invoice.chasing_status = "promised"
        invoice.next_action_at = None
        invoice.human_review_required = False
        invoice.human_review_reason = None
        message = (
            "Payment extension approved; chasing is paused until the promised date."
        )

    elif action == "reject_extension":
        if reason != "payment_extension_request":
            raise HTTPException(
                status_code=409,
                detail="This invoice is not awaiting extension approval.",
            )
        _restart_chasing(invoice, now)
        message = (
            "Payment extension rejected; a fresh Day 0 follow-up cycle has started."
        )

    elif action == "resolve_dispute":
        if (
            reason != "customer_disputed_invoice"
            or invoice.chasing_status != "disputed"
        ):
            raise HTTPException(
                status_code=409,
                detail="This invoice is not awaiting dispute resolution.",
            )
        _restart_chasing(invoice, now)
        message = "Dispute resolved; a fresh Day 0 follow-up cycle has started."

    elif action == "resume_chasing":
        if reason not in {
            "no_customer_response",
            "promised_payment_date_passed",
            "payment_promise_missing_date",
            "ambiguous_customer_reply",
            "manual_review",
        }:
            raise HTTPException(
                status_code=409,
                detail="This invoice cannot be resumed with this action.",
            )
        _restart_chasing(invoice, now)
        message = "Invoice resumed with a fresh Day 0 follow-up cycle."

    elif action == "close_invoice":
        closable_reasons = {
            "no_customer_response",
            "promised_payment_date_passed",
            "customer_disputed_invoice",
            "customer_unsubscribe_request",
            "payment_promise_missing_date",
            "ambiguous_customer_reply",
            "customer_contact_change_requested",
            "manual_review",
        }
        if reason not in closable_reasons:
            raise HTTPException(
                status_code=409,
                detail="This invoice cannot be closed with this review action.",
            )
        if invoice.status != "overdue":
            raise HTTPException(
                status_code=409, detail="Only open overdue invoices can be closed."
            )
        invoice.status = "closed"
        invoice.chasing_status = "completed"
        invoice.next_action_at = None
        invoice.promised_payment_date = None
        invoice.promised_amount = None
        invoice.dispute_reason = None
        invoice.human_review_required = False
        invoice.human_review_reason = None
        message = "Invoice closed by the operator; no further chasing will occur."

    else:
        raise HTTPException(status_code=422, detail="Unsupported review action")

    after = _snapshot(invoice)
    record_audit_event(
        db,
        actor_label=actor[:120],
        event_type=f"human_review.{action}",
        entity_type="invoice",
        entity_id=invoice.id,
        before_state=before,
        after_state=after,
        details={
            "action": action,
            "message": message,
            **({"note": payload.note} if payload.note else {}),
        },
        request=request,
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    updated_invoice = db.scalar(
        select(Invoice)
        .options(joinedload(Invoice.customer))
        .where(Invoice.id == invoice_id)
    )
    return ReviewActionResponse(
        message=message,
        action=action,
        invoice=InvoiceRead.model_validate(updated_invoice),
    )
