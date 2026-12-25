"""Single-process scheduler for autonomous invoice and reply workers."""

from __future__ import annotations

import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from app.core.config import get_settings
from app.services.followup_worker import run_worker_once
from app.services.reply_processor import process_replies

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("autonomous-workers")


def run_followups() -> None:
    try:
        result = run_worker_once()
        logger.info("follow-up cycle: %s", result.to_dict())
    except Exception:
        logger.exception("follow-up cycle failed")


def run_decision_maker() -> None:
    settings = get_settings()
    try:
        result = process_replies(limit=settings.decision_maker_batch_size)
        logger.info("decision-maker cycle: %s", result.to_dict())
    except Exception:
        logger.exception("decision-maker cycle failed")


def main() -> None:
    settings = get_settings()
    if not settings.auto_workers_enabled:
        logger.info("Automatic workers disabled by AUTO_WORKERS_ENABLED")
        return

    followup_interval = settings.followup_worker_interval_seconds
    decision_interval = settings.decision_maker_worker_interval_seconds
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        run_followups,
        trigger="interval",
        seconds=followup_interval,
        id="invoice-followup-worker",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=None,
        # First tick runs after the configured interval.
    )
    scheduler.add_job(
        run_decision_maker,
        trigger="interval",
        seconds=decision_interval,
        id="customer-reply-decision-maker",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=None,
        # First tick runs after the configured interval.
    )
    logger.info(
        "Autonomous workers starting: follow-ups every %ss; reply processing every %ss. "
        "All outbound email remains simulated.",
        followup_interval,
        decision_interval,
    )
    # Run both once at startup, then on their independent intervals.
    run_followups()
    run_decision_maker()
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown(wait=False)


if __name__ == "__main__":
    main()
