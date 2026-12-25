import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.llm.schemas import (
    CustomerReplyAnalysis,
    DisputeInfo,
    PaymentCommitment,
    PaymentInfo,
    ReplyAnalysis,
    validate_reply_analysis,
)
from app.services.reply_decision_engine import apply_reply_decision


def analysis(intent, confidence=0.95, **overrides):
    payment = PaymentInfo(
        commitments=list(overrides.get("payment_commitments", ())),
        payment_reference=overrides.get("payment_reference"),
        partial_payment_amount=overrides.get("partial_payment_amount"),
        partial_payment=overrides.get("partial_payment", False),
    )
    dispute = DisputeInfo(
        reason=overrides.get("dispute_reason"),
        requires_investigation=overrides.get("requires_investigation", False),
        disputed_amount=overrides.get("disputed_amount"),
    )
    return CustomerReplyAnalysis(
        intent=intent,
        summary=overrides.get("summary", "Customer reply summary"),
        confidence=confidence,
        payment=payment,
        dispute=dispute,
        requested_extension_date=overrides.get("requested_extension_date"),
        requests_invoice_copy=overrides.get("requests_invoice_copy", False),
        updated_email=overrides.get("contact_update_email"),
        unsubscribe=overrides.get("unsubscribe", False),
        needs_human_review=overrides.get("needs_human_review", False),
        human_review_reason=overrides.get("human_review_reason"),
    )


class ReplyDecisionTests(unittest.TestCase):
    def setUp(self):
        self.invoice = SimpleNamespace(
            chasing_status="active",
            next_action_at=object(),
            promised_payment_date=None,
            promised_amount=None,
            dispute_reason=None,
            human_review_required=False,
            human_review_reason=None,
        )
        self.customer = SimpleNamespace(contact_opt_out=False)

    def test_dated_promise_pauses_chasing(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis(
                "payment_promise",
                payment_commitments=(
                    PaymentCommitment(
                        payment_date=date(2026, 12, 30),
                        amount=Decimal(5000),
                    ),
                ),
            ),
        )
        self.assertEqual(result.action, "pause_chasing")
        self.assertEqual(self.invoice.chasing_status, "promised")
        self.assertIsNone(self.invoice.next_action_at)
        self.assertEqual(self.invoice.promised_payment_date, date(2026, 12, 30))
        self.assertEqual(self.invoice.promised_amount, Decimal(5000))

    def test_multiple_installments_are_preserved(self):
        parsed = analysis(
            "payment_promise",
            payment_commitments=(
                PaymentCommitment(
                    payment_date=date(2026, 12, 30), amount=Decimal(2000)
                ),
                PaymentCommitment(payment_date=date(2027, 1, 5), amount=Decimal(3000)),
            ),
        )
        self.assertEqual(len(parsed.payment_commitments), 2)
        result = apply_reply_decision(
            invoice=self.invoice, customer=self.customer, analysis=parsed
        )
        self.assertEqual(self.invoice.promised_payment_date, date(2026, 12, 30))
        self.assertEqual(self.invoice.promised_amount, Decimal(5000))
        self.assertEqual(result.action, "pause_chasing")

    def test_single_payment_fields_are_exposed_to_existing_decision_engine(self):
        parsed = CustomerReplyAnalysis(
            intent="payment_promise",
            confidence=0.95,
            summary="Will pay on 30 December",
            payment=PaymentInfo(
                payment_date=date(2026, 12, 30),
                payment_amount=Decimal(5000),
            ),
            dispute=DisputeInfo(),
        )
        self.assertEqual(len(parsed.payment_commitments), 1)
        result = apply_reply_decision(
            invoice=self.invoice, customer=self.customer, analysis=parsed
        )
        self.assertEqual(result.action, "pause_chasing")
        self.assertEqual(self.invoice.promised_amount, Decimal(5000))

    def test_promise_without_date_escalates(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis("payment_promise"),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertEqual(
            self.invoice.human_review_reason, "payment_promise_missing_date"
        )

    def test_promise_without_date_keeps_specific_reason_even_if_model_flags_review(
        self,
    ):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis("payment_promise", needs_human_review=True),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertEqual(
            self.invoice.human_review_reason, "payment_promise_missing_date"
        )

    def test_contact_update_is_sent_to_human_review(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis(
                "contact_update",
                contact_update_email="new.ap@example.com",
            ),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertEqual(
            self.invoice.human_review_reason,
            "customer_contact_change_requested",
        )

    def test_extension_request_requires_human_approval(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis(
                "payment_extension_request",
                requested_extension_date=date(2027, 1, 10),
            ),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertEqual(self.invoice.chasing_status, "needs_attention")
        self.assertEqual(self.invoice.human_review_reason, "payment_extension_request")

    def test_dispute_pauses_and_escalates(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis("dispute", dispute_reason="Damaged goods"),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertEqual(self.invoice.chasing_status, "disputed")
        self.assertEqual(self.invoice.dispute_reason, "Damaged goods")
        self.assertEqual(self.invoice.human_review_reason, "customer_disputed_invoice")

    def test_specific_dispute_intent_is_not_hidden_by_model_review_flag(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis(
                "dispute",
                needs_human_review=True,
                human_review_reason="Dispute needs further review by finance.",
                dispute_reason="Short shipment",
            ),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertEqual(self.invoice.chasing_status, "disputed")
        self.assertEqual(self.invoice.human_review_reason, "customer_disputed_invoice")

    def test_paid_claim_waits_for_confirmation(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis("already_paid", payment_reference="UTR-123"),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertEqual(self.invoice.chasing_status, "awaiting_confirmation")
        self.assertEqual(self.invoice.human_review_reason, "customer_claims_payment")

    def test_payment_claim_keeps_confirmation_controls_when_model_flags_review(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis("already_paid", needs_human_review=True),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertEqual(self.invoice.chasing_status, "awaiting_confirmation")
        self.assertEqual(self.invoice.human_review_reason, "customer_claims_payment")

    def test_unsubscribe_opts_customer_out(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis("unsubscribe", unsubscribe=True),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertTrue(self.customer.contact_opt_out)

    def test_unsubscribe_intent_opts_customer_out_even_without_boolean_flag(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis("unsubscribe", unsubscribe=False),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertTrue(self.customer.contact_opt_out)
        self.assertEqual(self.invoice.chasing_status, "needs_attention")

    def test_low_confidence_escalates(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis("other", confidence=0.3),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertEqual(self.invoice.chasing_status, "needs_attention")

    def test_long_model_review_explanation_uses_bounded_reason_code(self):
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis(
                "other",
                confidence=0.4,
                human_review_reason="Model explanation " * 80,
            ),
        )
        self.assertEqual(result.action, "pause_and_escalate")
        self.assertEqual(self.invoice.human_review_reason, "ambiguous_customer_reply")
        self.assertLessEqual(len(self.invoice.human_review_reason), 200)

    def test_information_keeps_existing_schedule(self):
        original_next_action = self.invoice.next_action_at
        result = apply_reply_decision(
            invoice=self.invoice,
            customer=self.customer,
            analysis=analysis("general_query", summary="Forwarded to finance"),
        )
        self.assertEqual(result.action, "log_and_continue")
        self.assertEqual(self.invoice.chasing_status, "active")
        self.assertIs(self.invoice.next_action_at, original_next_action)

    def test_structured_output_validation(self):
        payload = {
            "intent": "already_paid",
            "summary": "Payment sent by NEFT",
            "confidence": 0.98,
            "payment": {
                "payment_date": None,
                "payment_amount": None,
                "payment_reference": "UTR-123",
                "partial_payment": False,
                "commitments": [],
                "partial_payment_amount": None,
            },
            "dispute": {
                "reason": None,
                "disputed_amount": None,
                "requires_investigation": False,
            },
            "requested_extension_date": None,
            "requests_invoice_copy": False,
            "updated_email": None,
            "unsubscribe": False,
            "needs_human_review": False,
            "human_review_reason": None,
        }
        parsed = validate_reply_analysis(payload)
        self.assertIsInstance(parsed, CustomerReplyAnalysis)
        self.assertIsInstance(parsed, ReplyAnalysis)
        self.assertEqual(parsed.intent, "already_paid")
        self.assertEqual(parsed.payment.payment_reference, "UTR-123")
        self.assertEqual(parsed.payment_reference, "UTR-123")

    def test_schema_fields_have_developer_descriptions(self):
        schema = CustomerReplyAnalysis.model_json_schema()
        self.assertTrue(schema["properties"]["payment"]["description"])
        self.assertTrue(schema["properties"]["dispute"]["description"])
        self.assertTrue(schema["properties"]["intent"]["description"])

    def test_database_representation_is_json_serializable(self):
        parsed = analysis(
            "payment_promise",
            payment_commitments=(
                PaymentCommitment(
                    payment_date=date(2026, 12, 30),
                    amount=Decimal("1250.50"),
                ),
            ),
        )
        serialized = parsed.to_dict()
        self.assertEqual(
            serialized["payment"]["commitments"][0]["payment_date"],
            "2026-12-30",
        )
        self.assertEqual(
            serialized["payment"]["commitments"][0]["amount"],
            "1250.50",
        )


if __name__ == "__main__":
    unittest.main()
