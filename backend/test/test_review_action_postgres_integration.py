"""Opt-in PostgreSQL regression test for the joinedload/FOR UPDATE review path.

Run with RUN_POSTGRES_INTEGRATION_TESTS=1 to exercise a real DB transaction.
The enclosing transaction is rolled back, so the sample invoice is unchanged.
"""

import os
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db
from app.core.database import engine
from app.main import app
from app.models import Invoice


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_INTEGRATION_TESTS") == "1",
    "opt-in PostgreSQL integration test",
)
class ReviewActionPostgresIntegrationTests(unittest.TestCase):
    def test_confirm_payment_with_joined_customer_and_row_lock(self):
        connection = engine.connect()
        outer = connection.begin()
        TestSession = sessionmaker(
            bind=connection,
            autoflush=False,
            autocommit=False,
            join_transaction_mode="create_savepoint",
        )
        invoice_id = connection.execute(
            select(Invoice.id)
            .where(
                Invoice.human_review_required.is_(True),
                Invoice.human_review_reason == "customer_claims_payment",
            )
            .limit(1)
        ).scalar_one_or_none()
        if invoice_id is None:
            outer.rollback()
            connection.close()
            self.skipTest("No invoice currently requires human review")

        def override_get_db():
            db = TestSession()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(app, raise_server_exceptions=False) as client:
                response = client.post(
                    f"/api/v1/review-queue/{invoice_id}/actions",
                    json={"action": "confirm_payment"},
                    headers={"X-Operator-Name": "integration-test"},
                )
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["invoice"]["status"], "paid")
        finally:
            app.dependency_overrides.clear()
            outer.rollback()
            connection.close()


if __name__ == "__main__":
    unittest.main()
