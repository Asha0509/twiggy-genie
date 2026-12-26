"""Accounts and tokens. One token mechanism for web login, MCP clients and eval users."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import rules, schemas
from app.errors import AppError
from app.models import Token, User

TOKEN_DAYS = 60
_hasher = PasswordHasher()
# Verified against when the email is unknown, so both failures take the same time.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _new_user(city: str, **fields: object) -> User:
    lat, lng = rules.CITY_CENTRES[city]
    return User(city=city, lat=lat, lng=lng, **fields)


def issue_token(db: Session, user: User) -> str:
    raw = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(days=TOKEN_DAYS)
    db.add(Token(token_hash=_hash_token(raw), user_id=user.id, expires_at=expires))
    db.commit()
    return raw


def user_for_token(db: Session, raw: str) -> User | None:
    token = db.get(Token, _hash_token(raw))
    if token is None or token.revoked_at is not None or token.expires_at <= datetime.now(UTC):
        return None
    return db.get(User, token.user_id)


def revoke_token(db: Session, raw: str) -> None:
    token = db.get(Token, _hash_token(raw))
    if token is not None and token.revoked_at is None:
        token.revoked_at = datetime.now(UTC)
        db.commit()


def create_eval_user(db: Session, data: schemas.EvalTokenIn) -> str:
    user = _new_user(
        data.city,
        name="Eval user",
        address=f"Test address, {data.city}",
        diet=data.diet,
        allergens=data.allergens,
        budget=data.budget,
    )
    db.add(user)
    db.flush()
    return issue_token(db, user)


def signup(db: Session, data: schemas.SignupIn) -> str:
    user = _new_user(
        data.city,
        email=data.email.lower(),
        password_hash=_hasher.hash(data.password),
        name=data.name,
        address=data.address,
        diet=data.diet,
        allergens=data.allergens,
        budget=data.budget,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError("EMAIL_TAKEN", "An account with this email exists.", "Log in.") from None
    return issue_token(db, user)


def login(db: Session, data: schemas.LoginIn) -> str:
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    try:
        _hasher.verify(
            user.password_hash if user and user.password_hash else _DUMMY_HASH, data.password
        )
    except VerificationError:
        user = None
    if user is None:
        raise AppError("LOGIN_FAILED", "Wrong email or password.", "Check both and try again.")
    return issue_token(db, user)


def profile(user: User) -> schemas.Profile:
    return schemas.Profile.model_validate(user, from_attributes=True)


def update_profile(db: Session, user: User, data: schemas.ProfileIn) -> schemas.Profile:
    # None clears only the budget; the other fields are required in the profile.
    sent = data.model_dump(exclude_unset=True)
    changes = {k: v for k, v in sent.items() if v is not None or k == "budget"}
    if "city" in changes:
        user.lat, user.lng = rules.CITY_CENTRES[changes["city"]]
    for field, value in changes.items():
        setattr(user, field, value)
    db.commit()
    return profile(user)
