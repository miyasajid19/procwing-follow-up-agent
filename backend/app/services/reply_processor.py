"""Process pending customer replies through structured extraction and business rules."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.database import SessionLocal
from app.llm.client import LLMClient
from app.models.customer_reply import CustomerReply
from app.models.invoice import Invoice
from app.services.audit import record_audit_event
from app.services.reply_decision_engine import apply_reply_decision

INDIA_TZ = ZoneInfo("Asia/Kolkata")


@dataclass
class ReplyProcessingSummary:
    """Counts and errors produced by one reply-processing batch."""

    processed: int = 0
    paused: int = 0
    escalated: int = 0
    continued: int = 0
    failed: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _invoice_snapshot(invoice: Invoice) -> dict[str, object]:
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
        "human_review_required": invoice.human_review_required,
        "human_review_reason": invoice.human_review_reason,
        "customer_opt_out": invoice.customer.contact_opt_out,
    }


def process_replies(
    *,
    limit: int = 100,
    retry_failed: bool = False,
    client: LLMClient | None = None,
) -> ReplyProcessingSummary:
    """Claim and process a batch of replies with row locking and audit events."""
    if limit <= 0:
        raise ValueError("limit must be positive")

    summary = ReplyProcessingSummary()
    statuses = ["pending", "failed"] if retry_failed else ["pending"]

    with SessionLocal() as session:
        candidate_ids = session.scalars(
            select(CustomerReply.id)
            .where(CustomerReply.processing_status.in_(statuses))
            .order_by(CustomerReply.received_at, CustomerReply.id)
            .limit(limit)
        ).all()

    if not candidate_ids:
        return summary

    llm = client

    for reply_id in candidate_ids:
        reply_processed = False
        reply_decision = None

        try:
            with SessionLocal() as session, session.begin():
                reply = session.scalar(
                    select(CustomerReply)
                    .options(
                        joinedload(CustomerReply.invoice).joinedload(Invoice.customer)
                    )
                    .where(
                        CustomerReply.id == reply_id,
                        CustomerReply.processing_status.in_(statuses),
                    )
                    .with_for_update(skip_locked=True, of=CustomerReply)
                )

                if reply is None:
                    summary.skipped += 1
                    continue

                invoice = reply.invoice
                try:
                    with session.begin_nested():
                        customer = invoice.customer
                        before = _invoice_snapshot(invoice)
                        now = datetime.now(INDIA_TZ)

                        if llm is None:
                            llm = LLMClient()
                        analysis = llm.analyze_reply(
                            reply_text=reply.reply_text,
                            invoice_no=invoice.invoice_no,
                            invoice_amount=str(invoice.amount_inr),
                            due_date=invoice.due_date.isoformat(),
                            customer_name=customer.name,
                            current_date=now.date().isoformat(),
                        )
                        reply_decision = apply_reply_decision(
                            invoice=invoice,
                            customer=customer,
                            analysis=analysis,
                        )

                        reply.intent = analysis.intent
                        reply.analysis_json = analysis.to_dict()
                        reply.processing_status = "processed"
                        reply.processed_at = now
                        reply.processing_error = None

                        record_audit_event(
                            session,
                            actor_label="system",
                            event_type="reply.processed",
                            entity_type="invoice",
                            entity_id=invoice.id,
                            before_state=before,
                            after_state=_invoice_snapshot(invoice),
                            details={
                                "reply_id": reply.id,
                                "source": reply.source,
                                "intent": analysis.intent,
                                "decision": reply_decision.action,
                                "summary": analysis.summary,
                                "message": (
                                    "Customer reply analyzed and the corresponding "
                                    "business rule was applied."
                                ),
                            },
                        )

                    reply_processed = True
                except Exception as exc:  # noqa: BLE001 - record per-reply failures without stopping the batch  # noqa: BLE001 - isolate a failed reply and allow later replies to run
                    reply.processing_status = "failed"
                    reply.processing_error = f"{type(exc).__name__}: {exc}"[:2000]
                    summary.failed += 1
                    summary.errors.append(
                        f"reply_id={reply_id}: {type(exc).__name__}: {exc}"
                    )
                    record_audit_event(
                        session,
                        actor_label="system",
                        event_type="reply.processing_failed",
                        entity_type="invoice",
                        entity_id=invoice.id,
                        details={
                            "reply_id": reply.id,
                            "error_type": type(exc).__name__,
                            "message": "Customer reply processing failed and remains eligible for retry.",
                        },
                    )

            if reply_processed:
                summary.processed += 1
                if reply_decision.action == "pause_and_escalate":
                    summary.escalated += 1
                    summary.paused += 1
                elif reply_decision.action == "pause_chasing":
                    summary.paused += 1
                else:
                    summary.continued += 1

        except Exception as exc:  # noqa: BLE001 - isolate per-reply failures so the batch continues
            summary.failed += 1
            summary.errors.append(f"reply_id={reply_id}: {type(exc).__name__}: {exc}")

    return summary
