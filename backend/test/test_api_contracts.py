import unittest
from datetime import date, timedelta

from pydantic import ValidationError

from app.main import app
from app.schemas.api import ReviewActionRequest


class TestApiContracts(unittest.TestCase):
    def test_review_extension_requires_date(self):
        with self.assertRaises(ValidationError):
            ReviewActionRequest(action="approve_extension")

    def test_review_extension_accepts_future_date(self):
        payload = ReviewActionRequest(
            action="approve_extension",
            extension_date=date.today() + timedelta(days=5),
        )
        self.assertEqual(payload.action, "approve_extension")

    def test_non_extension_action_rejects_extension_date(self):
        with self.assertRaises(ValidationError):
            ReviewActionRequest(
                action="confirm_payment",
                extension_date=date.today() + timedelta(days=5),
            )

    def test_api_routes_are_registered(self):
        paths = app.openapi()["paths"]
        self.assertIn("/health", paths)
        self.assertIn("/api/v1/dashboard/summary", paths)
        self.assertIn("/api/v1/invoices", paths)
        self.assertIn("/api/v1/review-queue/{invoice_id}/actions", paths)
        self.assertIn("/api/v1/audit-logs", paths)
        self.assertIn("/api/v1/workers/decision-maker/run-once", paths)


if __name__ == "__main__":
    unittest.main()
