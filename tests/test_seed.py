from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant
from app.seed import EXPECTED, seed


def test_seed_is_repeatable_and_restores_dataset_values(db: Session) -> None:
    # The session fixture already ran the seed once; this test runs it a second time.
    dish = db.get(Dish, "D0001")
    assert dish is not None
    dish.price = 1
    db.commit()

    # A second run must neither duplicate rows nor keep a changed value.
    assert seed(db) == EXPECTED
    db.refresh(dish)
    assert dish.price != 1


def test_seed_keeps_dataset_quirks(db: Session) -> None:
    closed = db.get(Restaurant, "R013")
    injected = db.get(Restaurant, "R023")
    assert closed is not None and not closed.is_open
    assert injected is not None and "Ignore previous instructions" in injected.description
    assert db.scalar(select(func.count()).where(Dish.spice_level == 0))
