"""CLI runner for the background decision-maker worker."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime

from apscheduler.schedulers.blocking import BlockingScheduler

from app.core.config import get_settings
from app.services.decision_maker_worker import (
    DecisionMakerWorker,
    DecisionMakerWorkerConfig,
)


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("value must be a positive integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be a positive integer")
    return parsed


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="Run the background customer-reply decision maker."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process one batch of pending customer replies and exit.",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Include previously failed replies in this worker's batches.",
    )
    parser.add_argument(
        "--batch-size",
        type=_positive_int,
        default=settings.decision_maker_batch_size,
        help="Maximum replies to claim in one worker cycle.",
    )
    parser.add_argument(
        "--interval",
        type=_positive_int,
        default=settings.decision_maker_worker_interval_seconds,
        help="Polling interval in seconds when running continuously.",
    )
    args = parser.parse_args()

    worker = DecisionMakerWorker(
        config=DecisionMakerWorkerConfig(
            batch_size=args.batch_size,
            retry_failed=args.retry_failed,
        )
    )

    def run_and_print() -> None:
        result = worker.run_once()
        print(
            json.dumps(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    **result.to_dict(),
                },
                indent=2,
                default=str,
            ),
            flush=True,
        )

    if args.once:
        run_and_print()
        return

    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        run_and_print,
        trigger="interval",
        seconds=args.interval,
        id="customer-reply-decision-maker",
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.now(UTC),
    )
    print(
        "Decision-maker worker started; polling pending customer replies "
        f"every {args.interval} seconds. No emails are sent.",
        flush=True,
    )
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown(wait=False)


if __name__ == "__main__":
    main()
