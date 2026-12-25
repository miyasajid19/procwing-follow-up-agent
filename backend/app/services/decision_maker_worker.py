"""Background worker that turns customer replies into invoice decisions."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.llm.client import LLMClient
from app.services.reply_processor import ReplyProcessingSummary, process_replies


@dataclass(frozen=True)
class DecisionMakerWorkerConfig:
    """Runtime settings for a single decision-maker worker cycle."""

    batch_size: int = 100
    retry_failed: bool = False

    def __post_init__(self) -> None:
        if self.batch_size <= 0:
            raise ValueError("batch_size must be a positive integer")


class DecisionMakerWorker:
    """Process customer replies and apply deterministic invoice decisions.

    This worker does not expose HTTP endpoints and never sends customer emails.
    It updates reply and invoice state through the existing processor and
    deterministic decision engine.
    """

    def __init__(
        self,
        *,
        config: DecisionMakerWorkerConfig | None = None,
        client: LLMClient | None = None,
        processor: Callable[..., ReplyProcessingSummary] = process_replies,
    ) -> None:
        self.config = config or DecisionMakerWorkerConfig()
        self.client = client
        self.processor = processor

    def run_once(self) -> ReplyProcessingSummary:
        """Process one bounded batch of pending customer replies."""
        return self.processor(
            limit=self.config.batch_size,
            retry_failed=self.config.retry_failed,
            client=self.client,
        )
