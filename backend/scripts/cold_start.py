"""Wipe and reseed the Follow-Up Agent's PostgreSQL tables.

Run from the backend directory:
    uv run python -m scripts.cold_start --confirm

Only tables registered in this application's followup_agent schema are truncated.
Other databases and PostgreSQL schemas are not touched.
"""

import argparse

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import Base, engine
from app.models import (  # noqa: F401 - register every ORM table on Base.metadata
    AuditLog,
    Customer,
    CustomerReply,
    Invoice,
    OutboundEmail,
    PlaybookStep,
)
from app.models.base import DB_SCHEMA
from seed.seed_data import seed_database


def _application_tables() -> list[str]:
    """Return safely quoted table names belonging to this app schema."""
    preparer = engine.dialect.identifier_preparer
    tables = [
        table for table in Base.metadata.sorted_tables if table.schema == DB_SCHEMA
    ]
    if not tables:
        raise RuntimeError(
            f"No ORM tables found in schema {DB_SCHEMA!r}; refusing to truncate."
        )
    return [preparer.format_table(table) for table in tables]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Truncate all Follow-Up Agent data and load the original seed data."
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Required: confirm that all application data will be permanently deleted.",
    )
    args = parser.parse_args()

    if not args.confirm:
        parser.error(
            "No data was changed. Re-run with --confirm to truncate and reseed "
            f"the {DB_SCHEMA!r} schema."
        )

    if engine.dialect.name != "postgresql":
        raise RuntimeError(
            f"Expected PostgreSQL, got {engine.dialect.name!r}; refusing destructive reset."
        )

    tables = _application_tables()
    table_sql = ", ".join(tables)

    print(f"Preparing a clean seed in PostgreSQL schema {DB_SCHEMA!r}.")
    print(f"Application tables to truncate: {len(tables)}")
    for table in tables:
        print(f"  - {table}")

    # Keep truncate + seed in one transaction: a seed failure rolls back the wipe.
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE TABLE {table_sql} RESTART IDENTITY CASCADE"))
        with Session(
            bind=connection, autoflush=False, expire_on_commit=False
        ) as session:
            counts = seed_database(session)

    print("\nCold start completed successfully.")
    print("Seeded records:")
    for table, count in counts.items():
        print(f"  {table}: {count}")


if __name__ == "__main__":
    main()
