import unittest
from unittest.mock import Mock

from app.services.decision_maker_worker import (
    DecisionMakerWorker,
    DecisionMakerWorkerConfig,
)
from app.services.reply_processor import ReplyProcessingSummary


class DecisionMakerWorkerTests(unittest.TestCase):
    def test_run_once_passes_batch_configuration_to_processor(self):
        expected = ReplyProcessingSummary(processed=3, paused=1, escalated=1)
        processor = Mock(return_value=expected)
        worker = DecisionMakerWorker(
            config=DecisionMakerWorkerConfig(batch_size=25, retry_failed=True),
            processor=processor,
        )

        result = worker.run_once()

        self.assertIs(result, expected)
        processor.assert_called_once_with(
            limit=25,
            retry_failed=True,
            client=None,
        )

    def test_default_worker_configuration(self):
        worker = DecisionMakerWorker(processor=Mock())
        self.assertEqual(worker.config.batch_size, 100)
        self.assertFalse(worker.config.retry_failed)

    def test_non_positive_batch_size_is_rejected(self):
        for value in (0, -1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                DecisionMakerWorkerConfig(batch_size=value)


if __name__ == "__main__":
    unittest.main()
