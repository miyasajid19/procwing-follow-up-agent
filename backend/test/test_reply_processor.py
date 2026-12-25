import unittest
from contextlib import nullcontext
from unittest.mock import patch

from app.services.reply_processor import process_replies


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, candidate_ids=None, claimed_reply=None):
        self.candidate_ids = candidate_ids or []
        self.claimed_reply = claimed_reply

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def scalars(self, statement):
        return FakeResult(self.candidate_ids)

    def begin(self):
        return nullcontext()

    def scalar(self, statement):
        return self.claimed_reply


class ReplyProcessorTests(unittest.TestCase):
    def test_empty_queue_returns_without_initializing_llm(self):
        session = FakeSession(candidate_ids=[])

        with (
            patch("app.services.reply_processor.SessionLocal", return_value=session),
            patch("app.services.reply_processor.LLMClient") as llm_client,
        ):
            summary = process_replies()

        self.assertEqual(summary.processed, 0)
        self.assertEqual(summary.failed, 0)
        self.assertEqual(summary.skipped, 0)
        llm_client.assert_not_called()

    def test_non_positive_limit_is_rejected_before_database_access(self):
        with (
            patch("app.services.reply_processor.SessionLocal") as session_local,
            self.assertRaises(ValueError),
        ):
            process_replies(limit=0)
        session_local.assert_not_called()

    def test_locked_or_already_claimed_reply_is_counted_as_skipped(self):
        candidate_session = FakeSession(candidate_ids=[42])
        claim_session = FakeSession(claimed_reply=None)

        with (
            patch(
                "app.services.reply_processor.SessionLocal",
                side_effect=[candidate_session, claim_session],
            ),
            patch("app.services.reply_processor.LLMClient") as llm_client,
        ):
            summary = process_replies(limit=1)

        self.assertEqual(summary.skipped, 1)
        self.assertEqual(summary.processed, 0)
        llm_client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
