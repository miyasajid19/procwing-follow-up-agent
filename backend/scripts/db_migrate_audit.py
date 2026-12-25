"""Create the append-only audit log table without changing existing application data."""

from sqlalchemy import text

from app.core.database import engine
from app.models.audit_log import AuditLog
from app.models.base import DB_SCHEMA


def main() -> None:
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{DB_SCHEMA}"'))
        AuditLog.__table__.create(bind=connection, checkfirst=True)
    print("Audit log table is ready; existing application records were preserved.")


if __name__ == "__main__":
    main()
