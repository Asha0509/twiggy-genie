from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import schemas
from app.errors import AppError
from app.models import Token
from app.services import users
from tests.conftest import MakeUser


def test_eval_token_creates_user_at_city_centre(make_user: MakeUser) -> None:
    user, _ = make_user(diet="jain", allergens=["Peanuts", "milk"], city="pune", budget=500)
    assert (user.city, user.diet, user.allergens, user.budget) == (
        "Pune",
        "jain",
        ["dairy", "peanut"],
        500,
    )
    assert (user.lat, user.lng) == (18.5116, 73.8745)


@pytest.mark.parametrize(
    "bad",
    [
        {"diet": "vegan", "city": "Pune"},
        {"diet": "veg", "city": "Kolkata"},
        {"diet": "veg", "city": "Pune", "allergens": ["fish"]},
        {"diet": "veg", "city": "Pune", "budget": 0},
    ],
)
def test_eval_token_rejects_bad_input(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        schemas.EvalTokenIn.model_validate(bad)


def test_signup_login_and_tokens(db: Session) -> None:
    data = schemas.SignupIn(
        email="Asha.Test@example.com",
        password="correct horse",
        name="Asha",
        address="12 MG Road",
        city="Bengaluru",
        diet="veg",
    )
    first = users.signup(db, data)
    with pytest.raises(AppError) as taken:
        users.signup(db, data)
    assert taken.value.code == "EMAIL_TAKEN"

    token = users.login(
        db, schemas.LoginIn(email="asha.test@example.com", password="correct horse")
    )
    assert users.user_for_token(db, token) is not None
    for wrong in [("asha.test@example.com", "wrong pass"), ("nobody@example.com", "correct horse")]:
        with pytest.raises(AppError) as err:
            users.login(db, schemas.LoginIn(email=wrong[0], password=wrong[1]))
        assert err.value.code == "LOGIN_FAILED"

    users.revoke_token(db, first)
    assert users.user_for_token(db, first) is None
    assert users.user_for_token(db, "made-up") is None


def test_expired_token_is_refused(db: Session, make_user: MakeUser) -> None:
    _, token = make_user()
    row = db.get(Token, users._hash_token(token))
    assert row is not None
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert users.user_for_token(db, token) is None


def test_profile_update_cannot_clear_required_fields(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user()
    out = users.update_profile(
        db, user, schemas.ProfileIn(city="delhi", name=None, budget=None, allergens=["egg"])
    )
    assert (out.city, out.name, out.allergens, out.budget) == ("Delhi", "Eval user", ["egg"], None)
    assert (user.lat, user.lng) == (28.6225, 77.2146)
