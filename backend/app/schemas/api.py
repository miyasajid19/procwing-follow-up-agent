"""Public API request and response schemas."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

T = TypeVar("T")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


class CustomerBrief(ORMModel):
    id: int
    name: str
    contact_name: str
    contact_email: str
    contact_opt_out: bool


class CustomerRead(CustomerBrief):
    pass


class InvoiceBrief(ORMModel):
    id: int
    invoice_no: str
    invoice_date: date
    due_date: date
    amount_inr: Decimal
    status: str
    chasing_status: str
    human_review_required: bool


class InvoiceRead(InvoiceBrief):
    customer_id: int
    chase_started_at: datetime | None
    current_stage: int
    next_action_at: datetime | None
    promised_payment_date: date | None
    promised_amount: Decimal | None
    dispute_reason: str | None
    human_review_reason: str | None
    customer: CustomerBrief


class CustomerDetail(CustomerRead):
    invoices: list[InvoiceBrief]


class ReplyRead(ORMModel):
    id: int
    invoice_id: int
    reply_text: str
    source: str
    received_at: datetime
    processing_status: str
    intent: str | None
    analysis_json: dict | None
    processed_at: datetime | None
    processing_error: str | None
    invoice: InvoiceBrief


class OutboundEmailRead(ORMModel):
    id: int
    invoice_id: int
    recipient: str
    subject: str
    body: str
    stage_name: str
    status: str
    provider_message_id: str
    created_at: datetime
    invoice: InvoiceBrief


class DashboardSummary(BaseModel):
    total_invoices: int
    overdue_invoices: int
    active_chases: int
    promised_invoices: int
    awaiting_confirmation: int
    needs_attention: int
    human_review_required: int
    total_customers: int
    replies_pending: int
    replies_processed: int
    replies_failed: int
    simulated_emails: int


class ReviewActionRequest(BaseModel):
    action: Literal[
        "confirm_payment",
        "mark_payment_not_received",
        "approve_extension",
        "reject_extension",
        "resolve_dispute",
        "resume_chasing",
        "close_invoice",
    ]
    extension_date: date | None = None
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_action_fields(self) -> ReviewActionRequest:
        if self.action == "approve_extension" and self.extension_date is None:
            raise ValueError("extension_date is required when approving an extension")
        if self.action != "approve_extension" and self.extension_date is not None:
            raise ValueError("extension_date is only valid when approving an extension")
        if self.extension_date is not None and self.extension_date < date.today():
            raise ValueError("extension_date cannot be in the past")
        if self.action == "close_invoice" and not (self.note or "").strip():
            raise ValueError("A note is required when closing an invoice")
        if self.action != "close_invoice" and self.note is not None:
            raise ValueError("note is only valid when closing an invoice")
        if self.note is not None:
            self.note = self.note.strip()
        return self


class ReviewActionResponse(BaseModel):
    message: str
    action: str
    invoice: InvoiceRead


class AuditLogRead(ORMModel):
    id: int
    actor_label: str
    event_type: str
    entity_type: str | None
    entity_id: str | None
    before_state: dict | None
    after_state: dict | None
    details: dict | None
    ip_address: str | None
    user_agent: str | None
    request_id: str | None
    created_at: datetime


class WorkerRunRequest(BaseModel):
    batch_size: int = Field(default=5, ge=1, le=20)
    retry_failed: bool = False


class WorkerStatus(BaseModel):
    pending_replies: int
    failed_replies: int
    processed_replies: int
    active_invoices: int
    due_followups: int
    human_review_required: int


class WorkerRunResponse(BaseModel):
    worker: str
    result: dict
