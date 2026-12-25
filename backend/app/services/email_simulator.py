"""Safe email simulator: records outbound messages in PostgreSQL and never sends email."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.invoice import Invoice
from app.models.outbound_email import OutboundEmail
from app.models.playbook_step import PlaybookStep


@dataclass(frozen=True)
class SimulatedEmailResult:
    email: OutboundEmail
    created: bool


def _render(template: str, values: dict[str, str]) -> str:
    return template.format_map(_SafeFormat(values))


class _SafeFormat(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def simulate_email(
    session: Session,
    *,
    invoice: Invoice,
    playbook_step: PlaybookStep,
) -> SimulatedEmailResult:
    """Create an idempotent simulated email, unique per invoice chase cycle and step."""
    customer: Customer = invoice.customer
    recipient = customer.contact_email.strip()
    if not recipient:
        raise ValueError(f"Invoice {invoice.invoice_no} has no customer email address")

    cycle_started = invoice.chase_started_at
    cycle_key = cycle_started.isoformat() if cycle_started is not None else "initial"
    idempotency_key = (
        f"invoice:{invoice.id}:cycle:{cycle_key}:playbook-step:{playbook_step.id}"
    )
    existing = session.scalar(
        select(OutboundEmail).where(OutboundEmail.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return SimulatedEmailResult(email=existing, created=False)

    values = {
        "invoice_no": invoice.invoice_no,
        "contact_name": customer.contact_name,
        "customer_name": customer.name,
        "amount_inr": str(invoice.amount_inr),
        "due_date": invoice.due_date.isoformat(),
    }
    record = OutboundEmail(
        invoice_id=invoice.id,
        recipient=recipient,
        subject=_render(playbook_step.subject_template, values),
        body=_render(playbook_step.body_template, values),
        stage_name=playbook_step.name,
        status="simulated",
        idempotency_key=idempotency_key,
        provider_message_id=f"SIM-{uuid4().hex[:16].upper()}",
    )
    session.add(record)
    session.flush()
    return SimulatedEmailResult(email=record, created=True)
