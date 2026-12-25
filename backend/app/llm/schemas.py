"""Pydantic schemas for extracting structured information from customer replies."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ReplyIntent = Literal[
    "payment_promise",
    "already_paid",
    "dispute",
    "invoice_copy_request",
    "payment_extension_request",
    "contact_update",
    "unsubscribe",
    "out_of_office",
    "general_query",
    "other",
]


class PaymentCommitment(BaseModel):
    """One payment installment explicitly promised by the customer."""

    model_config = ConfigDict(extra="forbid")

    payment_date: date | None = Field(
        default=None,
        description=(
            "Calendar date on which the customer explicitly commits to make this "
            "payment installment. Use null when no reliable date is stated."
        ),
    )
    amount: Decimal | None = Field(
        default=None,
        ge=0,
        description=(
            "Monetary amount for this promised installment, in the invoice currency. "
            "Use null when the customer does not specify an amount."
        ),
    )


class PaymentInfo(BaseModel):
    """Payment claims, promises, and transaction details found in the reply."""

    model_config = ConfigDict(extra="forbid")

    payment_date: date | None = Field(
        default=None,
        description=(
            "Date the customer says payment was made, or the primary promised "
            "payment date. Do not treat a promise as proof of payment."
        ),
    )
    payment_amount: Decimal | None = Field(
        default=None,
        ge=0,
        description=(
            "Amount the customer says they paid or promises to pay. Use null if "
            "the amount is not explicitly stated."
        ),
    )
    payment_reference: str | None = Field(
        default=None,
        description=(
            "Transaction identifier supplied by the customer, such as a UTR, "
            "bank reference, cheque number, or payment confirmation ID."
        ),
    )
    partial_payment: bool = Field(
        default=False,
        description=(
            "True only when the customer indicates that the payment is partial "
            "and does not settle the full outstanding invoice."
        ),
    )
    commitments: list[PaymentCommitment] = Field(
        default_factory=list,
        description=(
            "Every distinct future payment installment promised by the customer. "
            "Keep multiple installments as separate entries; do not include "
            "payments the customer merely claims to have already made."
        ),
    )
    partial_payment_amount: Decimal | None = Field(
        default=None,
        ge=0,
        description=(
            "Amount of the partial payment, if explicitly stated. This is distinct "
            "from the total outstanding invoice balance."
        ),
    )


class DisputeInfo(BaseModel):
    """Details about an invoice, amount, delivery, or service dispute."""

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(
        default=None,
        description=(
            "Customer's stated reason for disputing the invoice, such as incorrect "
            "pricing, quantity, damaged goods, missing delivery, or service quality."
        ),
    )
    disputed_amount: Decimal | None = Field(
        default=None,
        ge=0,
        description=(
            "Specific monetary amount the customer explicitly says is disputed. "
            "Use null if no amount is identified."
        ),
    )
    requires_investigation: bool = Field(
        default=False,
        description=(
            "True when the dispute needs investigation or a decision from the "
            "finance, sales, or operations team."
        ),
    )


class CustomerReplyAnalysis(BaseModel):
    """Structured, factual extraction of a customer's accounts-receivable reply."""

    model_config = ConfigDict(extra="forbid")

    intent: ReplyIntent = Field(
        description=(
            "The single primary intent expressed by the customer. Choose the "
            "closest supported category; do not infer intent from missing information."
        ),
    )
    confidence: float = Field(
        ge=0,
        le=1,
        description=(
            "Model confidence in the primary intent classification, from 0.0 "
            "(very uncertain) to 1.0 (very certain)."
        ),
    )
    summary: str = Field(
        min_length=1,
        description=(
            "Concise factual summary of the customer's message, preserving the "
            "important request, claim, commitment, or concern."
        ),
    )
    payment: PaymentInfo = Field(
        description=(
            "Payment-related facts, including claims of payment, references, "
            "partial payments, and future installment commitments."
        ),
    )
    dispute: DisputeInfo = Field(
        description=(
            "Dispute details, including the customer's reason, any disputed amount, "
            "and whether investigation is required."
        ),
    )
    requested_extension_date: date | None = Field(
        default=None,
        description=(
            "Latest date by which the customer requests permission to pay. This is "
            "a request, not an approved extension or a confirmed payment promise."
        ),
    )
    requests_invoice_copy: bool = Field(
        default=False,
        description=(
            "True when the customer explicitly asks for a copy of the invoice, "
            "bill, or supporting invoice document."
        ),
    )
    updated_email: str | None = Field(
        default=None,
        description=(
            "New email address the customer explicitly provides for future contact. "
            "Do not infer or correct an address that was not supplied."
        ),
    )
    unsubscribe: bool = Field(
        default=False,
        description=(
            "True when the customer explicitly asks not to receive further "
            "follow-up or collection emails."
        ),
    )
    needs_human_review: bool = Field(
        default=False,
        description=(
            "True when the reply is ambiguous, contradictory, sensitive, or needs "
            "a human decision before automated processing can safely continue."
        ),
    )
    human_review_reason: str | None = Field(
        default=None,
        description=(
            "Short explanation of why a person should review the reply. Use null "
            "when human review is not required."
        ),
    )

    @field_validator("summary")
    @classmethod
    def summary_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("summary must not be blank")
        return value.strip()

    @property
    def payment_commitments(self) -> tuple[PaymentCommitment, ...]:
        """Compatibility accessor used by the existing deterministic decision engine."""
        if self.payment.commitments:
            return tuple(self.payment.commitments)
        if (
            self.payment.payment_date is not None
            or self.payment.payment_amount is not None
        ):
            return (
                PaymentCommitment(
                    payment_date=self.payment.payment_date,
                    amount=self.payment.payment_amount,
                ),
            )
        return ()

    @property
    def dispute_reason(self) -> str | None:
        """Compatibility accessor for the decision engine's existing flat interface."""
        return self.dispute.reason

    @property
    def payment_reference(self) -> str | None:
        """Compatibility accessor for the decision engine's existing flat interface."""
        return self.payment.payment_reference

    @property
    def partial_payment_amount(self) -> Decimal | None:
        """Compatibility accessor for the existing persistence and decision code."""
        return self.payment.partial_payment_amount

    @property
    def contact_update_email(self) -> str | None:
        """Compatibility accessor for the decision engine's existing flat interface."""
        return self.updated_email

    @property
    def other_action(self) -> str:
        """Legacy field retained as a derived value for existing decision rules."""
        if self.unsubscribe:
            return "unsubscribe"
        if self.requests_invoice_copy:
            return "invoice_copy"
        if self.updated_email:
            return "contact_update"
        if self.intent == "out_of_office":
            return "out_of_office"
        return "none"

    def to_dict(self) -> dict:
        """Return a JSON-serializable nested representation for database storage."""
        return self.model_dump(mode="json")


# Keep the previous public name available while callers migrate to the clearer name.
ReplyAnalysis = CustomerReplyAnalysis


def validate_reply_analysis(payload: object) -> CustomerReplyAnalysis:
    """Validate an untrusted dictionary using the customer reply Pydantic schema."""
    return CustomerReplyAnalysis.model_validate(payload)
