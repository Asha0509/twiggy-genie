from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Base
from app.seed import seed


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = settings.test_database_url
    # The tests drop every table, so never let them near the main database.
    if not url or url == settings.database_url:
        pytest.fail("Set TEST_DATABASE_URL in .env to a separate database: tests wipe it.")
    eng = create_engine(url)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    # Seed once per run: every test reads the catalogue, and a seed is slow over the network.
    with Session(eng) as session:
        seed(session)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    with Session(engine) as session:
        yield session
