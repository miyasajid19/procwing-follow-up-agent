import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from fastapi import HTTPException
from starlette.requests import Request

from app.api.v1.endpoints.reviews import apply_human_review_action
from app.models.audit_log import AuditLog
from app.schemas.api import ReviewActionRequest


def make_invoice(**overrides):
    values = {
        "id": 17,
        "invoice_no": "INV-TEST-17",
        "invoice_date": date(2026, 1, 1),
        "due_date": date(2026, 1, 15),
        "amount_inr": Decimal("1250.00"),
        "status": "overdue",
        "chasing_status": "active",
        "customer_id": 3,
        "chase_started_at": None,
        "current_stage": 2,
        "next_action_at": None,
        "promised_payment_date": None,
        "promised_amount": None,
        "dispute_reason": None,
        "human_review_required": True,
        "human_review_reason": "manual_review",
        "customer": SimpleNamespace(
            id=3,
            name="Test Customer",
            contact_name="Tester",
            contact_email="test@example.invalid",
            contact_opt_out=False,
        ),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class FakeDB:
    def __init__(self, invoice):
        self.invoice = invoice
        self.added = []
        self.commit_count = 0
        self.rollback_count = 0
        self.fail_commit = False

    def scalar(self, statement):
        return self.invoice

    def add(self, item):
        self.added.append(item)

    def commit(self):
        if self.fail_commit:
            raise RuntimeError("simulated database failure")
        self.commit_count += 1

    def rollback(self):
        self.rollback_count += 1


def make_request():
    return Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/review-queue/17/actions",
            "raw_path": b"/api/v1/review-queue/17/actions",
            "query_string": b"",
            "headers": [
                (b"x-request-id", b"req-test-17"),
                (b"user-agent", b"review-action-test"),
            ],
            "client": ("127.0.0.1", 43210),
            "server": ("testserver", 80),
        }
    )


class ReviewActionTests(unittest.TestCase):
    def run_action(
        self, invoice, action, extension_date=None, operator="qa-reviewer", note=None
    ):
        db = FakeDB(invoice)
        payload = ReviewActionRequest(
            action=action, extension_date=extension_date, note=note
        )
        result = apply_human_review_action(
            invoice_id=17,
            payload=payload,
            request=make_request(),
            db=db,
            operator_name=operator,
        )
        return result, db

    def test_confirm_payment_marks_paid_and_audits(self):
        result, db = self.run_action(
            make_invoice(human_review_reason="customer_claims_payment"),
            "confirm_payment",
        )
        self.assertEqual(result.invoice.status, "paid")
        self.assertEqual(result.invoice.chasing_status, "completed")
        self.assertFalse(result.invoice.human_review_required)
        self.assert_audit(db, "human_review.confirm_payment", "qa-reviewer")
        self.assertEqual(db.added[0].before_state["status"], "overdue")
        self.assertEqual(db.added[0].after_state["status"], "paid")

    def test_approve_extension_pauses_until_future_date_and_audits(self):
        extension = date(2027, 1, 10)
        result, db = self.run_action(
            make_invoice(human_review_reason="payment_extension_request"),
            "approve_extension",
            extension,
        )
        self.assertEqual(result.invoice.chasing_status, "promised")
        self.assertEqual(result.invoice.promised_payment_date, extension)
        self.assertIsNone(result.invoice.next_action_at)
        self.assert_audit(db, "human_review.approve_extension", "qa-reviewer")

    def test_reject_extension_resumes_chasing_and_clears_promise(self):
        invoice = make_invoice(
            human_review_reason="payment_extension_request",
            promised_payment_date=date(2027, 1, 10),
            promised_amount=Decimal("1000.00"),
        )
        result, db = self.run_action(invoice, "reject_extension")
        self.assertEqual(result.invoice.chasing_status, "active")
        self.assertIsNone(result.invoice.promised_payment_date)
        self.assertIsNone(result.invoice.promised_amount)
        self.assertIsNotNone(result.invoice.next_action_at)
        self.assertEqual(result.invoice.current_stage, 1)
        self.assertIsNotNone(result.invoice.chase_started_at)
        self.assert_audit(db, "human_review.reject_extension", "qa-reviewer")

    def test_resolve_dispute_clears_reason_and_starts_a_fresh_cycle(self):
        invoice = make_invoice(
            chasing_status="disputed",
            dispute_reason="Amount mismatch",
            human_review_reason="customer_disputed_invoice",
        )
        result, db = self.run_action(invoice, "resolve_dispute")
        self.assertEqual(result.invoice.chasing_status, "active")
        self.assertIsNone(result.invoice.dispute_reason)
        self.assertEqual(result.invoice.current_stage, 1)
        self.assertIsNotNone(result.invoice.chase_started_at)
        self.assertIsNotNone(result.invoice.next_action_at)
        self.assert_audit(db, "human_review.resolve_dispute", "qa-reviewer")

    def test_resume_chasing_for_eligible_overdue_invoice(self):
        result, db = self.run_action(make_invoice(), "resume_chasing")
        self.assertEqual(result.invoice.chasing_status, "active")
        self.assertEqual(result.invoice.current_stage, 1)
        self.assertIsNotNone(result.invoice.chase_started_at)
        self.assertIsNotNone(result.invoice.next_action_at)
        self.assert_audit(db, "human_review.resume_chasing", "qa-reviewer")

    def test_mark_payment_not_received_starts_a_fresh_cycle(self):
        invoice = make_invoice(
            human_review_reason="customer_claims_payment", current_stage=3
        )
        result, db = self.run_action(invoice, "mark_payment_not_received")
        self.assertEqual(result.invoice.chasing_status, "active")
        self.assertEqual(result.invoice.current_stage, 1)
        self.assertIsNotNone(result.invoice.chase_started_at)
        self.assertIsNotNone(result.invoice.next_action_at)
        self.assertFalse(result.invoice.human_review_required)
        self.assert_audit(db, "human_review.mark_payment_not_received", "qa-reviewer")

    def test_close_invoice_requires_note_and_stops_chasing(self):
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            ReviewActionRequest(action="close_invoice")
        result, db = self.run_action(
            make_invoice(human_review_reason="no_customer_response"),
            "close_invoice",
            note="Operator reviewed the account and closed it.",
        )
        self.assertEqual(result.invoice.status, "closed")
        self.assertEqual(result.invoice.chasing_status, "completed")
        self.assertIsNone(result.invoice.next_action_at)
        self.assertFalse(result.invoice.human_review_required)
        self.assertEqual(
            db.added[0].details["note"], "Operator reviewed the account and closed it."
        )
        self.assert_audit(db, "human_review.close_invoice", "qa-reviewer")

    def test_empty_operator_label_is_rejected(self):
        db = FakeDB(make_invoice())
        with self.assertRaises(HTTPException) as caught:
            apply_human_review_action(
                invoice_id=17,
                payload=ReviewActionRequest(action="confirm_payment"),
                request=make_request(),
                db=db,
                operator_name="   ",
            )
        self.assertEqual(caught.exception.status_code, 422)
        self.assertEqual(db.commit_count, 0)
        self.assertEqual(db.added, [])

    def test_resume_chasing_is_blocked_for_opted_out_customer(self):
        invoice = make_invoice()
        invoice.customer.contact_opt_out = True
        self.assert_http_error(409, invoice, "resume_chasing")

    def test_resume_chasing_is_blocked_for_non_overdue_invoice(self):
        self.assert_http_error(409, make_invoice(status="paid"), "resume_chasing")

    def test_extension_actions_require_extension_review_reason(self):
        self.assert_http_error(
            409, make_invoice(), "approve_extension", date(2027, 1, 10)
        )
        self.assert_http_error(409, make_invoice(), "reject_extension")

    def test_resolve_dispute_requires_disputed_state(self):
        self.assert_http_error(409, make_invoice(), "resolve_dispute")

    def test_action_requires_invoice_awaiting_review(self):
        self.assert_http_error(
            409, make_invoice(human_review_required=False), "confirm_payment"
        )

    def test_missing_invoice_returns_404(self):
        db = FakeDB(None)
        with self.assertRaises(HTTPException) as caught:
            apply_human_review_action(
                invoice_id=17,
                payload=ReviewActionRequest(action="confirm_payment"),
                request=make_request(),
                db=db,
            )
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(db.added, [])
        self.assertEqual(db.commit_count, 0)

    def test_audit_and_invoice_change_share_commit(self):
        invoice = make_invoice(human_review_reason="customer_claims_payment")
        db = FakeDB(invoice)
        db.fail_commit = True
        with self.assertRaises(RuntimeError):
            apply_human_review_action(
                invoice_id=17,
                payload=ReviewActionRequest(action="confirm_payment"),
                request=make_request(),
                db=db,
                operator_name="qa-reviewer",
            )
        self.assertEqual(db.rollback_count, 1)
        self.assertEqual(db.commit_count, 0)
        self.assertEqual(len(db.added), 1)

    def test_audit_captures_request_metadata(self):
        _, db = self.run_action(
            make_invoice(human_review_reason="customer_claims_payment"),
            "confirm_payment",
        )
        audit = db.added[0]
        self.assertIsInstance(audit, AuditLog)
        self.assertEqual(audit.request_id, "req-test-17")
        self.assertEqual(audit.user_agent, "review-action-test")
        self.assertEqual(audit.ip_address, "127.0.0.1")

    def assert_audit(self, db, event_type, actor):
        self.assertEqual(db.commit_count, 1)
        self.assertEqual(len(db.added), 1)
        audit = db.added[0]
        self.assertIsInstance(audit, AuditLog)
        self.assertEqual(audit.event_type, event_type)
        self.assertEqual(audit.entity_type, "invoice")
        self.assertEqual(audit.entity_id, "17")
        self.assertEqual(audit.actor_label, actor)
        self.assertIsNotNone(audit.before_state)
        self.assertIsNotNone(audit.after_state)

    def assert_http_error(self, expected_status, invoice, action, extension_date=None):
        db = FakeDB(invoice)
        with self.assertRaises(HTTPException) as caught:
            apply_human_review_action(
                invoice_id=17,
                payload=ReviewActionRequest(
                    action=action, extension_date=extension_date
                ),
                request=make_request(),
                db=db,
                operator_name="qa-reviewer",
            )
        self.assertEqual(caught.exception.status_code, expected_status)
        self.assertEqual(db.added, [])
        self.assertEqual(db.commit_count, 0)


if __name__ == "__main__":
    unittest.main()
