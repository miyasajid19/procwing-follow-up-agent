"""CLI for replaying pending seeded customer replies through the LLM and decision engine."""

from __future__ import annotations

import argparse
import json

from app.services.reply_processor import process_replies


def main() -> None:
    parser = argparse.ArgumentParser(description="Process pending customer replies.")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args()
    result = process_replies(limit=args.limit, retry_failed=args.retry_failed)
    print(json.dumps(result.to_dict(), indent=2, default=str))


if __name__ == "__main__":
    main()
