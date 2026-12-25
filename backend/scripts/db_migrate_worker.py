"""Add worker state columns and indexes without dropping existing data."""

from sqlalchemy import text

from app.core.database import engine
from app.models.base import DB_SCHEMA


def main() -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                f'ALTER TABLE "{DB_SCHEMA}"."invoices" '
                "ADD COLUMN IF NOT EXISTS chasing_status VARCHAR(30) NOT NULL DEFAULT 'not_started'"
            )
        )
        connection.execute(
            text(
                f'ALTER TABLE "{DB_SCHEMA}"."invoices" '
                "ADD COLUMN IF NOT EXISTS current_stage INTEGER NOT NULL DEFAULT 1"
            )
        )
        connection.execute(
            text(
                f'ALTER TABLE "{DB_SCHEMA}"."invoices" '
                "ADD COLUMN IF NOT EXISTS next_action_at TIMESTAMPTZ NULL"
            )
        )
        connection.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS ix_followup_invoice_due_start "
                f'ON "{DB_SCHEMA}"."invoices" (status, chasing_status, due_date)'
            )
        )
        connection.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS ix_followup_invoice_next_action "
                f'ON "{DB_SCHEMA}"."invoices" (chasing_status, next_action_at)'
            )
        )
    print(
        "Worker columns and indexes are ready. Existing invoice records were preserved."
    )


if __name__ == "__main__":
    main()
