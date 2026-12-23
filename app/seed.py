"""Create the tables and load data/raw. Safe to repeat: rows are upserted by dataset ID."""

import json
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Base, Dish, Restaurant

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
EXPECTED = (120, 3000)


def seed(session: Session) -> tuple[int, int]:
    """Upsert restaurants, then dishes (they reference restaurants). Returns both counts."""
    for model, filename in ((Restaurant, "restaurants.json"), (Dish, "dishes.json")):
        rows = json.loads((RAW / filename).read_text(encoding="utf-8"))
        stmt = insert(model)
        # Repeating the seed restores the dataset's values instead of failing on duplicates.
        updates = {col: stmt.excluded[col] for col in rows[0] if col != "id"}
        # Rows passed separately are sent in batches, not compiled into one huge statement.
        session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=updates), rows)
    session.commit()
    restaurants = session.scalar(select(func.count()).select_from(Restaurant)) or 0
    dishes = session.scalar(select(func.count()).select_from(Dish)) or 0
    return restaurants, dishes


def main() -> None:
    # Imported here so tests can import seed() without an engine for the main database.
    from app.db import SessionLocal, engine

    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        counts = seed(session)
    print(f"{counts[0]} restaurants, {counts[1]} dishes")
    if counts != EXPECTED:
        sys.exit(f"Expected {EXPECTED[0]} restaurants and {EXPECTED[1]} dishes")


if __name__ == "__main__":
    main()
