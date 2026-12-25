from sqlalchemy import inspect, text

from app.core.database import engine
from app.models.base import DB_SCHEMA


def main() -> None:
    inspector = inspect(engine)
    if not inspector.has_schema(DB_SCHEMA):
        print(
            f"Schema '{DB_SCHEMA}' does not exist yet. Run: uv run python scripts/db_seed.py"
        )
        return

    print(f"Database schema: {DB_SCHEMA}")
    with engine.connect() as connection:
        for table_name in inspector.get_table_names(schema=DB_SCHEMA):
            count = connection.execute(
                text(f'SELECT COUNT(*) FROM "{DB_SCHEMA}"."{table_name}"')
            ).scalar_one()
            print(f"- {table_name}: {count} rows")


if __name__ == "__main__":
    main()
