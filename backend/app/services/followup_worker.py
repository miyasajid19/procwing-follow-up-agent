"""Database-driven invoice follow-up worker.

The worker creates simulated outbound-email records only; it never delivers email.
The playbook's final step escalates silence to the human workspace.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, func, select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import Customer, CustomerReply, Invoice, OutboundEmail, PlaybookStep
from app.services.audit import record_audit_event
from app.services.email_simulator import simulate_email


def simulated_day_seconds() -> int:
    """Number of real seconds representing one playbook day."""
    return get_settings().followup_simulated_day_seconds


@dataclass
class WorkerSummary:
    invoices_started: int = 0
    emails_simulated: int = 0
    invoices_completed: int = 0
    invoices_escalated: int = 0
    invoices_checked: int = 0
    errors: list[str] = field(default_factory=list)
    planned_actions: list[dict[str, object]] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _eligible_new_query(now: datetime):
    return (
        select(Invoice)
        .join(Customer, Customer.id == Invoice.customer_id)
        .where(
            Customer.contact_opt_out.is_(False),
            Invoice.status == "overdue",
            Invoice.due_date < now.date(),
            Invoice.chase_started_at.is_(None),
            Invoice.chasing_status == "not_started",
            Invoice.human_review_required.is_(False),
        )
        .order_by(Invoice.id)
    )


def _eligible_due_query(now: datetime):
    return (
        select(Invoice)
        .join(Customer, Customer.id == Invoice.customer_id)
        .where(
            Customer.contact_opt_out.is_(False),
            Invoice.status == "overdue",
            Invoice.chasing_status == "active",
            Invoice.human_review_required.is_(False),
            Invoice.next_action_at.is_not(None),
            Invoice.next_action_at <= now,
        )
        .order_by(Invoice.next_action_at, Invoice.id)
    )


def _expired_promises_query(now: datetime):
    return (
        select(Invoice)
        .where(
            Invoice.chasing_status == "promised",
            Invoice.human_review_required.is_(False),
            Invoice.promised_payment_date.is_not(None),
            Invoice.promised_payment_date < now.date(),
        )
        .order_by(Invoice.promised_payment_date, Invoice.id)
    )


def _exhausted_playbooks_query(*, final_step_name: str, step_count: int):
    """Find legacy completed chases with a final notice but no reply after it."""
    final_notice_at = (
        select(func.max(OutboundEmail.created_at))
        .where(
            OutboundEmail.invoice_id == Invoice.id,
            OutboundEmail.stage_name == final_step_name,
        )
        .correlate(Invoice)
        .scalar_subquery()
    )
    reply_after_final = exists(
        select(CustomerReply.id).where(
            CustomerReply.invoice_id == Invoice.id,
            CustomerReply.received_at > final_notice_at,
        )
    )
    return (
        select(Invoice)
        .where(
            Invoice.status == "overdue",
            Invoice.chasing_status == "completed",
            Invoice.current_stage > step_count,
            Invoice.human_review_required.is_(False),
            final_notice_at.is_not(None),
            ~reply_after_final,
        )
        .order_by(Invoice.id)
    )


def _snapshot(invoice: Invoice) -> dict[str, object]:
    return {
        "status": getattr(invoice, "status", None),
        "chasing_status": getattr(invoice, "chasing_status", None),
        "current_stage": getattr(invoice, "current_stage", None),
        "next_action_at": (
            invoice.next_action_at.isoformat()
            if getattr(invoice, "next_action_at", None)
            else None
        ),
        "human_review_required": getattr(invoice, "human_review_required", False),
        "human_review_reason": getattr(invoice, "human_review_reason", None),
    }


def _escalate_for_silence(
    session, invoice: Invoice, summary: WorkerSummary, *, reason: str
) -> None:
    before = _snapshot(invoice)
    invoice.chasing_status = "needs_attention"
    invoice.next_action_at = None
    invoice.human_review_required = True
    invoice.human_review_reason = reason
    summary.invoices_escalated += 1
    record_audit_event(
        session,
        actor_label="system",
        event_type="followup.escalated_to_workspace",
        entity_type="invoice",
        entity_id=invoice.id,
        before_state=before,
        after_state=_snapshot(invoice),
        details={
            "reason": reason,
            "message": (
                "The final playbook notice was sent and no customer reply was received."
                if reason == "no_customer_response"
                else "The promised payment date passed without recorded payment."
            ),
        },
    )


def preview_worker_run(*, now: datetime | None = None) -> WorkerSummary:
    """Read-only preview of new invoices, due steps, and expired promises."""
    now = now or datetime.now(UTC)
    summary = WorkerSummary()
    with SessionLocal() as session:
        steps = session.scalars(
            select(PlaybookStep).order_by(PlaybookStep.step_number)
        ).all()
        new_invoices = session.scalars(_eligible_new_query(now)).all()
        due_invoices = session.scalars(_eligible_due_query(now)).all()
        expired_promises = session.scalars(_expired_promises_query(now)).all()
        exhausted = session.scalars(
            _exhausted_playbooks_query(
                final_step_name=steps[-1].name,
                step_count=len(steps),
            )
        ).all()
        summary.invoices_checked = (
            len(new_invoices)
            + len(due_invoices)
            + len(expired_promises)
            + len(exhausted)
        )

        for invoice in expired_promises:
            summary.planned_actions.append(
                {
                    "invoice_no": invoice.invoice_no,
                    "stage": None,
                    "action": "escalate_expired_promise",
                }
            )
        for invoice in exhausted:
            summary.planned_actions.append(
                {
                    "invoice_no": invoice.invoice_no,
                    "stage": None,
                    "action": "escalate_no_customer_response",
                }
            )
        for invoice in new_invoices:
            summary.planned_actions.append(
                {
                    "invoice_no": invoice.invoice_no,
                    "stage": steps[0].name if steps else None,
                    "action": "start_chasing",
                }
            )
        for invoice in due_invoices:
            stage_number = invoice.current_stage
            if 1 <= stage_number <= len(steps):
                summary.planned_actions.append(
                    {
                        "invoice_no": invoice.invoice_no,
                        "stage": steps[stage_number - 1].name,
                        "action": "continue_chasing",
                    }
                )
            elif stage_number > len(steps):
                summary.planned_actions.append(
                    {
                        "invoice_no": invoice.invoice_no,
                        "stage": None,
                        "action": "escalate_no_customer_response",
                    }
                )

    summary.invoices_started = sum(
        1 for item in summary.planned_actions if item["action"] == "start_chasing"
    )
    return summary


def run_worker_once(*, now: datetime | None = None) -> WorkerSummary:
    """Start new overdue chases, send due steps, and escalate exhausted playbooks."""
    now = now or datetime.now(UTC)
    day_seconds = simulated_day_seconds()
    summary = WorkerSummary()

    with SessionLocal() as session:
        steps = session.scalars(
            select(PlaybookStep).order_by(PlaybookStep.step_number)
        ).all()
        if not steps:
            raise RuntimeError(
                "No playbook steps found. Seed playbook.json before running the worker."
            )

        new_invoices = session.scalars(
            _eligible_new_query(now).with_for_update(skip_locked=True)
        ).all()
        due_invoices = session.scalars(
            _eligible_due_query(now).with_for_update(skip_locked=True)
        ).all()
        expired_promises = session.scalars(
            _expired_promises_query(now).with_for_update(skip_locked=True)
        ).all()
        exhausted = session.scalars(
            _exhausted_playbooks_query(
                final_step_name=steps[-1].name,
                step_count=len(steps),
            ).with_for_update(skip_locked=True)
        ).all()
        summary.invoices_checked = (
            len(new_invoices)
            + len(due_invoices)
            + len(expired_promises)
            + len(exhausted)
        )

        for invoice in expired_promises:
            _escalate_for_silence(
                session, invoice, summary, reason="promised_payment_date_passed"
            )

        for invoice in exhausted:
            _escalate_for_silence(
                session, invoice, summary, reason="no_customer_response"
            )

        for invoice in [*new_invoices, *due_invoices]:
            try:
                with session.begin_nested():
                    if invoice.chasing_status == "not_started":
                        invoice.chase_started_at = now
                        invoice.chasing_status = "active"
                        invoice.current_stage = 1
                        invoice.next_action_at = now
                        summary.invoices_started += 1
                    elif invoice.chase_started_at is None:
                        # Recover inconsistent legacy rows without resetting their stage.
                        invoice.chase_started_at = now

                    if (
                        invoice.chasing_status == "active"
                        and invoice.current_stage > len(steps)
                    ):
                        _escalate_for_silence(
                            session, invoice, summary, reason="no_customer_response"
                        )
                        continue

                    if (
                        invoice.chasing_status != "active"
                        or invoice.current_stage > len(steps)
                        or invoice.next_action_at is None
                        or invoice.next_action_at > now
                    ):
                        continue

                    step = steps[invoice.current_stage - 1]
                    before_email = _snapshot(invoice)
                    result = simulate_email(
                        session,
                        invoice=invoice,
                        playbook_step=step,
                    )
                    if result.created:
                        summary.emails_simulated += 1
                        record_audit_event(
                            session,
                            actor_label="system",
                            event_type="followup.email_simulated",
                            entity_type="invoice",
                            entity_id=invoice.id,
                            before_state=before_email,
                            after_state=_snapshot(invoice),
                            details={
                                "email_id": result.email.id,
                                "stage_name": step.name,
                                "playbook_day": step.day_offset,
                                "message": f"Simulated {step.name} for {invoice.invoice_no}.",
                            },
                        )

                    invoice.current_stage += 1
                    if invoice.current_stage <= len(steps):
                        next_step = steps[invoice.current_stage - 1]
                        invoice.next_action_at = invoice.chase_started_at + timedelta(
                            seconds=next_step.day_offset * day_seconds
                        )
                    else:
                        # The final notice is the end of the playbook. Silence is
                        # handed to a person instead of being marked completed.
                        _escalate_for_silence(
                            session, invoice, summary, reason="no_customer_response"
                        )
            except Exception as exc:  # noqa: BLE001 - isolate one invoice so the worker can continue
                summary.errors.append(
                    f"{invoice.invoice_no}: {type(exc).__name__}: {exc}"
                )

        session.commit()

    return summary
