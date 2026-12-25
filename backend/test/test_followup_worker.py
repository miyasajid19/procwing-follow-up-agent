import unittest
from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.models.customer import Customer
from app.models.invoice import Invoice
from app.models.playbook_step import PlaybookStep
from app.services.followup_worker import run_worker_once, simulated_day_seconds


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, batches):
        self.batches = list(batches)
        self.committed = False
        self.added = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def scalars(self, statement):
        return FakeResult(self.batches.pop(0))

    def begin_nested(self):
        return nullcontext()

    def add(self, item):
        self.added.append(item)

    def commit(self):
        self.committed = True


class FollowupWorkerTests(unittest.TestCase):
    def test_simulated_day_seconds_uses_centralized_settings(self):
        with patch(
            "app.services.followup_worker.get_settings",
            return_value=SimpleNamespace(followup_simulated_day_seconds=60),
        ):
            self.assertEqual(simulated_day_seconds(), 60)

    def test_new_invoice_runs_day_zero_step_and_schedules_day_three(self):
        customer = Customer(
            id=1,
            name="Acme Ltd",
            contact_name="Asha",
            contact_email="accounts@example.test",
            contact_opt_out=False,
        )
        invoice = Invoice(
            id=12,
            customer=customer,
            invoice_no="INV-TEST-12",
            invoice_date=date(2026, 11, 1),
            due_date=date(2026, 11, 15),
            amount_inr=Decimal("1250.50"),
            status="overdue",
            chasing_status="not_started",
            current_stage=1,
        )
        steps = [
            PlaybookStep(
                id=1,
                step_number=1,
                name="Reminder",
                day_offset=0,
                subject_template="s1",
                body_template="b1",
            ),
            PlaybookStep(
                id=2,
                step_number=2,
                name="Follow-up",
                day_offset=3,
                subject_template="s2",
                body_template="b2",
            ),
            PlaybookStep(
                id=3,
                step_number=3,
                name="Final notice",
                day_offset=7,
                subject_template="s3",
                body_template="b3",
            ),
        ]
        session = FakeSession([steps, [invoice], [], [], []])
        simulated = Mock(
            return_value=SimpleNamespace(created=True, email=SimpleNamespace(id=301))
        )
        now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)

        with (
            patch("app.services.followup_worker.SessionLocal", return_value=session),
            patch(
                "app.services.followup_worker.simulated_day_seconds", return_value=86400
            ),
            patch("app.services.followup_worker.simulate_email", simulated),
        ):
            summary = run_worker_once(now=now)

        self.assertEqual(summary.invoices_started, 1)
        self.assertEqual(summary.emails_simulated, 1)
        self.assertEqual(summary.invoices_completed, 0)
        self.assertEqual(invoice.chasing_status, "active")
        self.assertEqual(invoice.current_stage, 2)
        self.assertEqual(
            invoice.next_action_at,
            datetime(2026, 12, 28, 12, 0, tzinfo=UTC),
        )
        self.assertTrue(session.committed)
        simulated.assert_called_once()

    def test_active_invoice_without_chase_started_at_recovers_and_schedules_next_step(
        self,
    ):
        now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
        invoice = SimpleNamespace(
            id=13,
            invoice_no="INV-TEST-LEGACY",
            status="overdue",
            human_review_required=False,
            human_review_reason=None,
            chasing_status="active",
            chase_started_at=None,
            current_stage=2,
            next_action_at=now,
        )
        steps = [
            SimpleNamespace(step_number=1, name="Reminder", day_offset=0),
            SimpleNamespace(step_number=2, name="Follow-up", day_offset=3),
            SimpleNamespace(step_number=3, name="Final notice", day_offset=7),
        ]
        session = FakeSession([steps, [], [invoice], [], []])
        simulated = Mock(
            return_value=SimpleNamespace(created=True, email=SimpleNamespace(id=301))
        )

        with (
            patch("app.services.followup_worker.SessionLocal", return_value=session),
            patch(
                "app.services.followup_worker.simulated_day_seconds", return_value=86400
            ),
            patch("app.services.followup_worker.simulate_email", simulated),
        ):
            summary = run_worker_once(now=now)

        self.assertEqual(summary.errors, [])
        self.assertEqual(summary.emails_simulated, 1)
        self.assertEqual(invoice.chase_started_at, now)
        self.assertEqual(invoice.current_stage, 3)
        self.assertEqual(
            invoice.next_action_at, datetime(2027, 1, 1, 12, 0, tzinfo=UTC)
        )
        self.assertEqual(invoice.chasing_status, "active")
        simulated.assert_called_once()

    def test_final_notice_escalates_silence_to_human_review(self):
        now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
        invoice = SimpleNamespace(
            id=91,
            invoice_no="INV-TEST-FINAL",
            status="overdue",
            chasing_status="active",
            chase_started_at=now - timedelta(days=7),
            current_stage=3,
            next_action_at=now,
            human_review_required=False,
            human_review_reason=None,
        )
        steps = [
            SimpleNamespace(step_number=1, name="Reminder", day_offset=0),
            SimpleNamespace(step_number=2, name="Follow-up", day_offset=3),
            SimpleNamespace(step_number=3, name="Final notice", day_offset=7),
        ]
        session = FakeSession([steps, [], [invoice], [], []])
        simulated = Mock(
            return_value=SimpleNamespace(
                created=True,
                email=SimpleNamespace(id=501),
            )
        )

        with (
            patch("app.services.followup_worker.SessionLocal", return_value=session),
            patch("app.services.followup_worker.simulated_day_seconds", return_value=5),
            patch("app.services.followup_worker.simulate_email", simulated),
        ):
            summary = run_worker_once(now=now)

        self.assertEqual(summary.emails_simulated, 1)
        self.assertEqual(summary.invoices_escalated, 1)
        self.assertEqual(summary.errors, [])
        self.assertEqual(invoice.chasing_status, "needs_attention")
        self.assertTrue(invoice.human_review_required)
        self.assertEqual(invoice.human_review_reason, "no_customer_response")
        self.assertEqual(invoice.current_stage, 4)
        self.assertIsNone(invoice.next_action_at)
        self.assertEqual(len(session.added), 2)
        simulated.assert_called_once()

    def test_stale_active_invoice_past_final_stage_is_escalated_not_completed(self):
        now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
        invoice = SimpleNamespace(
            id=92,
            invoice_no="INV-TEST-STALE-FINAL",
            status="overdue",
            chasing_status="active",
            chase_started_at=now,
            current_stage=4,
            next_action_at=now,
            human_review_required=False,
            human_review_reason=None,
        )
        steps = [
            SimpleNamespace(step_number=1, name="Reminder", day_offset=0),
            SimpleNamespace(step_number=2, name="Follow-up", day_offset=3),
            SimpleNamespace(step_number=3, name="Final notice", day_offset=7),
        ]
        session = FakeSession([steps, [], [invoice], [], []])
        simulated = Mock()

        with (
            patch("app.services.followup_worker.SessionLocal", return_value=session),
            patch("app.services.followup_worker.simulated_day_seconds", return_value=5),
            patch("app.services.followup_worker.simulate_email", simulated),
        ):
            summary = run_worker_once(now=now)

        self.assertEqual(summary.invoices_escalated, 1)
        self.assertEqual(summary.invoices_completed, 0)
        self.assertEqual(invoice.human_review_reason, "no_customer_response")
        self.assertTrue(invoice.human_review_required)
        simulated.assert_not_called()

    def test_late_poll_catches_up_each_overdue_stage_without_skipping(self):
        chase_started = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
        now = chase_started + timedelta(seconds=40)
        invoice = SimpleNamespace(
            id=93,
            invoice_no="INV-TEST-CATCHUP",
            status="overdue",
            chasing_status="active",
            chase_started_at=chase_started,
            current_stage=2,
            next_action_at=chase_started + timedelta(seconds=15),
            human_review_required=False,
            human_review_reason=None,
        )
        steps = [
            SimpleNamespace(step_number=1, name="Reminder", day_offset=0),
            SimpleNamespace(step_number=2, name="Follow-up", day_offset=3),
            SimpleNamespace(step_number=3, name="Final notice", day_offset=7),
        ]
        first_session = FakeSession([steps, [], [invoice], [], []])
        second_session = FakeSession([steps, [], [invoice], [], []])
        first_email = Mock(
            return_value=SimpleNamespace(created=True, email=SimpleNamespace(id=601))
        )
        final_email = Mock(
            return_value=SimpleNamespace(created=True, email=SimpleNamespace(id=602))
        )

        with (
            patch(
                "app.services.followup_worker.SessionLocal", return_value=first_session
            ),
            patch("app.services.followup_worker.simulated_day_seconds", return_value=5),
            patch("app.services.followup_worker.simulate_email", first_email),
        ):
            first = run_worker_once(now=now)

        self.assertEqual(first.emails_simulated, 1)
        self.assertEqual(first.invoices_escalated, 0)
        self.assertEqual(invoice.current_stage, 3)
        self.assertEqual(invoice.next_action_at, chase_started + timedelta(seconds=35))
        self.assertEqual(invoice.chasing_status, "active")

        with (
            patch(
                "app.services.followup_worker.SessionLocal", return_value=second_session
            ),
            patch("app.services.followup_worker.simulated_day_seconds", return_value=5),
            patch("app.services.followup_worker.simulate_email", final_email),
        ):
            second = run_worker_once(now=now + timedelta(seconds=5))

        self.assertEqual(second.emails_simulated, 1)
        self.assertEqual(second.invoices_escalated, 1)
        self.assertEqual(invoice.current_stage, 4)
        self.assertEqual(invoice.human_review_reason, "no_customer_response")
        self.assertTrue(invoice.human_review_required)
        first_email.assert_called_once()
        final_email.assert_called_once()


if __name__ == "__main__":
    unittest.main()
