"""Add reply-processing and human-review fields without dropping existing data."""

from sqlalchemy import text

from app.core.database import engine
from app.models.base import DB_SCHEMA


def main() -> None:
    statements = [
        f'ALTER TABLE "{DB_SCHEMA}"."customers" ADD COLUMN IF NOT EXISTS contact_opt_out BOOLEAN NOT NULL DEFAULT FALSE',
        f'ALTER TABLE "{DB_SCHEMA}"."invoices" ADD COLUMN IF NOT EXISTS promised_payment_date DATE NULL',
        f'ALTER TABLE "{DB_SCHEMA}"."invoices" ADD COLUMN IF NOT EXISTS promised_amount NUMERIC(14, 2) NULL',
        f'ALTER TABLE "{DB_SCHEMA}"."invoices" ADD COLUMN IF NOT EXISTS dispute_reason TEXT NULL',
        f'ALTER TABLE "{DB_SCHEMA}"."invoices" ADD COLUMN IF NOT EXISTS human_review_required BOOLEAN NOT NULL DEFAULT FALSE',
        f'ALTER TABLE "{DB_SCHEMA}"."invoices" ADD COLUMN IF NOT EXISTS human_review_reason VARCHAR(200) NULL',
        f'ALTER TABLE "{DB_SCHEMA}"."customer_replies" ADD COLUMN IF NOT EXISTS processing_status VARCHAR(30) NOT NULL DEFAULT \'pending\'',
        f'ALTER TABLE "{DB_SCHEMA}"."customer_replies" ADD COLUMN IF NOT EXISTS intent VARCHAR(40) NULL',
        f'ALTER TABLE "{DB_SCHEMA}"."customer_replies" ADD COLUMN IF NOT EXISTS analysis_json JSON NULL',
        f'ALTER TABLE "{DB_SCHEMA}"."customer_replies" ADD COLUMN IF NOT EXISTS processed_at TIMESTAMPTZ NULL',
        f'ALTER TABLE "{DB_SCHEMA}"."customer_replies" ADD COLUMN IF NOT EXISTS processing_error TEXT NULL',
        f'CREATE INDEX IF NOT EXISTS ix_followup_reply_processing ON "{DB_SCHEMA}"."customer_replies" (processing_status, received_at)',
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    print(
        "Reply-processing and human-review fields are ready. Existing records were preserved."
    )


if __name__ == "__main__":
    main()
