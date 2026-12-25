"""Deterministic business rules for acting on a classified customer reply."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.llm.schemas import ReplyAnalysis
from app.models.customer import Customer
from app.models.invoice import Invoice


@dataclass(frozen=True)
class DecisionResult:
    action: str
    chasing_status: str
    human_review_required: bool
    reason: str


def _send_to_review(
    invoice: Invoice, reason_code: str, status: str = "needs_attention"
) -> DecisionResult:
    invoice.chasing_status = status
    invoice.next_action_at = None
    invoice.human_review_required = True
    invoice.human_review_reason = reason_code
    return DecisionResult(
        "pause_and_escalate",
        invoice.chasing_status,
        True,
        reason_code.replace("_", " "),
    )


def apply_reply_decision(
    *,
    invoice: Invoice,
    customer: Customer,
    analysis: ReplyAnalysis,
    minimum_confidence: float = 0.65,
) -> DecisionResult:
    """Apply validated extraction using deterministic rules; the LLM never writes state."""
    if (
        analysis.unsubscribe
        or analysis.intent == "unsubscribe"
        or analysis.other_action == "unsubscribe"
    ):
        customer.contact_opt_out = True
        return _send_to_review(invoice, "customer_unsubscribe_request")

    # These intents always require a person. Preserve their specific workflow even
    # when the model also sets needs_human_review; generic ambiguity must not hide
    # the correct dispute/payment decision controls in the workspace.
    if analysis.intent == "already_paid":
        return _send_to_review(
            invoice, "customer_claims_payment", "awaiting_confirmation"
        )

    if analysis.intent == "dispute":
        invoice.dispute_reason = analysis.dispute_reason or analysis.summary
        return _send_to_review(invoice, "customer_disputed_invoice", "disputed")

    if analysis.intent == "payment_extension_request":
        return _send_to_review(invoice, "payment_extension_request")

    if analysis.intent == "payment_promise":
        dated = [item for item in analysis.payment_commitments if item.payment_date]
        if not dated:
            return _send_to_review(invoice, "payment_promise_missing_date")
        if analysis.confidence < minimum_confidence or analysis.needs_human_review:
            return _send_to_review(invoice, "ambiguous_customer_reply")

        invoice.chasing_status = "promised"
        invoice.next_action_at = None
        invoice.promised_payment_date = min(item.payment_date for item in dated)
        amounts = [
            item.amount
            for item in analysis.payment_commitments
            if item.amount is not None
        ]
        invoice.promised_amount = sum(amounts, Decimal(0)) if amounts else None
        invoice.human_review_required = False
        invoice.human_review_reason = None
        return DecisionResult(
            "pause_chasing",
            invoice.chasing_status,
            False,
            "A dated payment commitment was recorded.",
        )

    # A new payment contact must be verified by a person before being trusted.
    if analysis.contact_update_email or analysis.intent == "contact_update":
        return _send_to_review(invoice, "customer_contact_change_requested")

    if analysis.confidence < minimum_confidence or analysis.needs_human_review:
        return _send_to_review(invoice, "ambiguous_customer_reply")

    # Informational replies do not alter the existing playbook schedule.
    return DecisionResult(
        "log_and_continue",
        invoice.chasing_status,
        invoice.human_review_required,
        "Informational reply logged; existing follow-up schedule is unchanged.",
    )
