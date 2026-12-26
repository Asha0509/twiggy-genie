import os
import socket
import threading
import time
from collections.abc import Callable, Iterator

import pytest
from dotenv import dotenv_values

# Point the app at the test database before anything imports app.config: the tests wipe it.
# Compared with the .env file, not os.environ, because this file sets DATABASE_URL itself.
_file = dotenv_values(".env")
_test = os.environ.get("TEST_DATABASE_URL") or _file.get("TEST_DATABASE_URL")
if not _test or _test == _file.get("DATABASE_URL"):
    raise pytest.UsageError("Set TEST_DATABASE_URL in .env to a separate database: tests wipe it.")
os.environ["DATABASE_URL"] = _test

import uvicorn  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import schemas  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, User  # noqa: E402
from app.seed import seed  # noqa: E402
from app.services import users  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database() -> None:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    # Seed once per run: every test reads the catalogue, and a seed is slow over the network.
    with SessionLocal() as session:
        seed(session)


@pytest.fixture
def db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


MakeUser = Callable[..., tuple[User, str]]


@pytest.fixture
def make_user(db: Session) -> MakeUser:
    """A fresh eval user and its token. Defaults: nonveg, no allergens, Bengaluru."""

    def make(
        diet: str = "nonveg",
        allergens: list[str] | None = None,
        city: str = "Bengaluru",
        budget: int | None = None,
    ) -> tuple[User, str]:
        data = schemas.EvalTokenIn.model_validate(
            {"diet": diet, "allergens": allergens or [], "city": city, "budget": budget}
        )
        token = users.create_eval_user(db, data)
        user = users.user_for_token(db, token)
        assert user is not None
        return user, token

    return make


@pytest.fixture(scope="session")
def base_url() -> Iterator[str]:
    """The whole app on a real port, so tests talk to it like an outside client."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()
