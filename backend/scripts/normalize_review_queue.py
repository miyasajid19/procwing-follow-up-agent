"""Normalize legacy free-text review reasons into stable workspace action codes."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.database import SessionLocal
from app.models import Invoice
from app.services.audit import record_audit_event

STABLE_REASONS = {
    "customer_claims_payment",
    "customer_disputed_invoice",
    "payment_extension_request",
    "customer_unsubscribe_request",
    "customer_contact_change_requested",
    "payment_promise_missing_date",
    "promised_payment_date_passed",
    "no_customer_response",
    "ambiguous_customer_reply",
    "manual_review",
}


def snapshot(invoice: Invoice) -> dict:
    return {
        "chasing_status": invoice.chasing_status,
        "human_review_reason": invoice.human_review_reason,
        "dispute_reason": invoice.dispute_reason,
        "promised_payment_date": (
            invoice.promised_payment_date.isoformat()
            if invoice.promised_payment_date
            else None
        ),
    }


def _payment_date(analysis: dict) -> date | None:
    payment = analysis.get("payment") or {}
    candidates = [payment.get("payment_date")]
    candidates.extend(
        item.get("payment_date")
        for item in payment.get("commitments", [])
        if isinstance(item, dict)
    )
    for value in candidates:
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            try:
                return date.fromisoformat(value)
            except ValueError:
                continue
    return None


def main() -> None:
    changed = 0
    with SessionLocal() as session:
        invoices = (
            session.scalars(
                select(Invoice)
                .options(joinedload(Invoice.customer))
                .where(Invoice.human_review_required.is_(True))
                .order_by(Invoice.id)
            )
            .unique()
            .all()
        )

        for invoice in invoices:
            before = snapshot(invoice)
            processed = [
                reply
                for reply in invoice.replies
                if reply.processing_status == "processed"
            ]
            latest = (
                max(processed, key=lambda reply: reply.received_at)
                if processed
                else None
            )
            analysis = (latest.analysis_json or {}) if latest else {}
            intent = (latest.intent or analysis.get("intent")) if latest else None

            if (
                invoice.chasing_status == "awaiting_confirmation"
                or intent == "already_paid"
            ):
                invoice.chasing_status = "awaiting_confirmation"
                reason = "customer_claims_payment"
            elif intent == "dispute":
                invoice.chasing_status = "disputed"
                dispute = analysis.get("dispute") or {}
                invoice.dispute_reason = (
                    dispute.get("reason")
                    or invoice.dispute_reason
                    or analysis.get("summary")
                )
                reason = "customer_disputed_invoice"
            elif intent == "payment_extension_request":
                invoice.chasing_status = "needs_attention"
                reason = "payment_extension_request"
            elif intent == "unsubscribe":
                invoice.customer.contact_opt_out = True
                invoice.chasing_status = "needs_attention"
                reason = "customer_unsubscribe_request"
            elif intent == "contact_update" or (
                analysis.get("updated_email") if analysis else None
            ):
                invoice.chasing_status = "needs_attention"
                reason = "customer_contact_change_requested"
            elif intent == "payment_promise":
                extracted_date = _payment_date(analysis)
                if extracted_date and extracted_date < date.today():
                    invoice.promised_payment_date = extracted_date
                    invoice.chasing_status = "needs_attention"
                    reason = "promised_payment_date_passed"
                elif (
                    invoice.promised_payment_date
                    and invoice.promised_payment_date < date.today()
                ):
                    reason = "promised_payment_date_passed"
                elif invoice.human_review_reason in STABLE_REASONS:
                    reason = invoice.human_review_reason
                else:
                    reason = "payment_promise_missing_date"
            elif invoice.customer.contact_opt_out:
                invoice.chasing_status = "needs_attention"
                reason = "customer_unsubscribe_request"
            elif invoice.human_review_reason in STABLE_REASONS:
                reason = invoice.human_review_reason
            else:
                invoice.chasing_status = "needs_attention"
                reason = "ambiguous_customer_reply"

            invoice.human_review_reason = reason
            after = snapshot(invoice)
            if before != after:
                record_audit_event(
                    session,
                    actor_label="system",
                    event_type="review.reason_normalized",
                    entity_type="invoice",
                    entity_id=invoice.id,
                    before_state=before,
                    after_state=after,
                    details={
                        "message": "Legacy human-review metadata normalized to a supported decision workflow.",
                        "reply_intent": intent,
                    },
                )
                changed += 1

        session.commit()

    print({"review_invoices_checked": len(invoices), "normalized": changed})


if __name__ == "__main__":
    main()
