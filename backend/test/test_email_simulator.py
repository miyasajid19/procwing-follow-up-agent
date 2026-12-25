import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

from app.models.customer import Customer
from app.models.invoice import Invoice
from app.models.playbook_step import PlaybookStep
from app.services.email_simulator import simulate_email


class EmailSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.customer = Customer(
            id=7,
            name="Acme Ltd",
            contact_name="Asha",
            contact_email="accounts@example.test",
        )
        self.invoice = Invoice(
            id=12,
            invoice_no="INV-TEST-12",
            amount_inr=Decimal("1250.50"),
            due_date=date(2026, 12, 1),
            customer=self.customer,
        )
        self.step = PlaybookStep(
            id=2,
            name="Follow-up",
            subject_template="Reminder {invoice_no}",
            body_template="Hello {contact_name}, amount {amount_inr}, due {due_date}",
        )
        self.session = Mock()
        self.session.scalar.return_value = None

    def test_creates_simulated_record_with_rendered_template(self):
        result = simulate_email(
            self.session, invoice=self.invoice, playbook_step=self.step
        )

        self.assertTrue(result.created)
        self.assertEqual(result.email.recipient, "accounts@example.test")
        self.assertEqual(result.email.subject, "Reminder INV-TEST-12")
        self.assertIn("Hello Asha", result.email.body)
        self.assertEqual(result.email.status, "simulated")
        self.assertEqual(
            result.email.idempotency_key,
            "invoice:12:cycle:initial:playbook-step:2",
        )
        self.session.add.assert_called_once_with(result.email)
        self.session.flush.assert_called_once()

    def test_existing_idempotency_key_prevents_duplicate_record(self):
        existing = SimpleNamespace(id=99, status="simulated")
        self.session.scalar.return_value = existing

        result = simulate_email(
            self.session, invoice=self.invoice, playbook_step=self.step
        )

        self.assertFalse(result.created)
        self.assertIs(result.email, existing)
        self.session.add.assert_not_called()
        self.session.flush.assert_not_called()

    def test_missing_recipient_is_rejected(self):
        self.customer.contact_email = "   "

        with self.assertRaisesRegex(ValueError, "has no customer email"):
            simulate_email(self.session, invoice=self.invoice, playbook_step=self.step)

        self.session.add.assert_not_called()

    def test_new_chase_cycle_has_a_distinct_idempotency_key(self):
        from datetime import UTC, datetime

        self.invoice.chase_started_at = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
        result = simulate_email(
            self.session, invoice=self.invoice, playbook_step=self.step
        )
        self.assertTrue(result.created)
        self.assertEqual(
            result.email.idempotency_key,
            "invoice:12:cycle:2026-12-25T12:00:00+00:00:playbook-step:2",
        )


if __name__ == "__main__":
    unittest.main()
