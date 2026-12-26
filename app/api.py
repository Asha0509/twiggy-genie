"""REST routes for the web page and the eval token. Same services as the MCP tools."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import schemas
from app.db import SessionLocal
from app.models import User
from app.services import cart, catalog, orders, users

COOKIE = "tg_session"
router = APIRouter(prefix="/api")


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


Db = Annotated[Session, Depends(get_db)]


def _raw_token(
    authorization: Annotated[str | None, Header()] = None,
    tg_session: Annotated[str | None, Cookie()] = None,
) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return tg_session


def current_user(db: Db, raw: Annotated[str | None, Depends(_raw_token)]) -> User:
    user = users.user_for_token(db, raw) if raw else None
    if user is None:
        raise HTTPException(401, "Log in first.")
    return user


Me = Annotated[User, Depends(current_user)]


def _set_cookie(response: Response, token: str) -> schemas.TokenOut:
    # HttpOnly: page scripts cannot read it, so an injected script cannot steal the session.
    response.set_cookie(
        COOKIE,
        token,
        max_age=users.TOKEN_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=True,
    )
    return schemas.TokenOut(token=token)


@router.post("/eval/token")
def eval_token(data: schemas.EvalTokenIn, db: Db) -> schemas.TokenOut:
    return schemas.TokenOut(token=users.create_eval_user(db, data))


@router.post("/signup")
def signup(data: schemas.SignupIn, db: Db, response: Response) -> schemas.TokenOut:
    return _set_cookie(response, users.signup(db, data))


@router.post("/login")
def login(data: schemas.LoginIn, db: Db, response: Response) -> schemas.TokenOut:
    return _set_cookie(response, users.login(db, data))


@router.post("/logout", status_code=204)
def logout(db: Db, response: Response, raw: Annotated[str | None, Depends(_raw_token)]) -> None:
    if raw:
        users.revoke_token(db, raw)
    response.delete_cookie(COOKIE)


@router.get("/me")
def me(user: Me) -> schemas.Profile:
    return users.profile(user)


@router.patch("/me")
def update_me(data: schemas.ProfileIn, user: Me, db: Db) -> schemas.Profile:
    return users.update_profile(db, user, data)


@router.get("/restaurants")
def search(
    user: Me,
    db: Db,
    query: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: Annotated[int | None, Query(ge=1)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    max_eta_minutes: Annotated[int | None, Query(ge=1)] = None,
    min_spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
) -> schemas.SearchOut:
    return catalog.search(
        db,
        user,
        query=query,
        cuisine=cuisine,
        veg_only=veg_only,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        min_spice=min_spice,
        limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: Me, db: Db) -> schemas.MenuOut:
    return catalog.menu(db, user, restaurant_id)


@router.get("/cart")
def view_cart(user: Me, db: Db) -> schemas.CartOut:
    return cart.view(db, user)


class AddIn(BaseModel):
    dish_id: str
    quantity: schemas.Quantity = 1
    replace_cart: bool = False


@router.post("/cart/items")
def add_to_cart(data: AddIn, user: Me, db: Db) -> schemas.CartOut:
    return cart.add(db, user, data.dish_id, data.quantity, data.replace_cart)


class PreviewIn(BaseModel):
    max_total: schemas.MaxTotal | None = None
    diet: schemas.Diet | None = None
    exclude_allergens: schemas.Allergens = []


@router.post("/orders/preview")
def preview(data: PreviewIn, user: Me, db: Db) -> schemas.PreviewOut:
    return orders.preview(db, user, data.max_total, data.diet, data.exclude_allergens)


class PlaceIn(BaseModel):
    confirmation_id: str


@router.post("/orders")
def place(data: PlaceIn, user: Me, db: Db) -> schemas.PlaceOut:
    return orders.place(db, user, data.confirmation_id)


@router.get("/orders/latest")
def latest(user: Me, db: Db) -> schemas.OrderOut:
    return orders.track(db, user)


@router.get("/orders/{order_id}")
def track(order_id: str, user: Me, db: Db) -> schemas.OrderOut:
    return orders.track(db, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, user: Me, db: Db) -> schemas.OrderOut:
    return orders.cancel(db, user, order_id)
