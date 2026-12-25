"""CLI entry point for the scheduled follow-up worker."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime

from apscheduler.schedulers.blocking import BlockingScheduler

from app.core.config import get_settings
from app.services.followup_worker import preview_worker_run, run_worker_once


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the simulated invoice follow-up worker."
    )
    parser.add_argument(
        "--once", action="store_true", help="Run one worker cycle and exit."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview eligible invoices without writing to PostgreSQL.",
    )
    args = parser.parse_args()

    if args.dry_run and not args.once:
        parser.error("--dry-run requires --once")

    if args.once:
        result = (
            preview_worker_run(now=datetime.now(UTC))
            if args.dry_run
            else run_worker_once()
        )
        print(json.dumps(result.to_dict(), indent=2, default=str))
        return

    interval = get_settings().followup_worker_interval_seconds
    if interval <= 0:
        parser.error("FOLLOWUP_WORKER_INTERVAL_SECONDS must be positive")

    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        run_worker_once,
        trigger="interval",
        seconds=interval,
        id="invoice-followup-worker",
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.now(UTC),
    )
    print(f"Follow-up worker scheduler started; polling every {interval} seconds.")
    print("Only simulated outbound-email records are created; no emails are delivered.")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown(wait=False)


if __name__ == "__main__":
    main()
