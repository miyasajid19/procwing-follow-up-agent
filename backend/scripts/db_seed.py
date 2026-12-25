from sqlalchemy import text

from app.core.database import Base, SessionLocal, engine
from app.models import Customer, CustomerReply, Invoice, OutboundEmail, PlaybookStep  # noqa: F401
from app.models.base import DB_SCHEMA
from seed.seed_data import seed_database


def main() -> None:
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{DB_SCHEMA}"'))
    # Creates any newly-added tables while preserving all existing records.
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as session:
        counts = seed_database(session)
    print("Seed completed:")
    for table, count in counts.items():
        print(f"  {table}: {count} inserted")


if __name__ == "__main__":
    main()
