"""REST routes for the web page and the eval token. Same services as the MCP tools."""

import json
import logging
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Annotated, Any

import anyio.to_thread
import httpx2
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from openai import RateLimitError
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import rules, schemas
from app.agent import loop
from app.agent.llm import LLM
from app.db import SessionLocal
from app.models import User
from app.ratelimit import limit
from app.services import cart, catalog, chat, orders, users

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


@router.get("/options")
def options() -> dict[str, list[str]]:
    """Choices for the sign-up form, from the same tables the server validates against."""
    return {"cities": list(rules.CITY_CENTRES), "allergens": list(rules.ALLERGENS)}


@router.post("/eval/token", dependencies=[Depends(limit("users", 120))])
def eval_token(data: schemas.EvalTokenIn, db: Db) -> schemas.TokenOut:
    return schemas.TokenOut(token=users.create_eval_user(db, data))


@router.post("/guest", dependencies=[Depends(limit("users", 60))])
def guest(data: schemas.EvalTokenIn, db: Db, response: Response) -> schemas.TokenOut:
    """Try Genie without an account: the same kind of user as an eval token, in a cookie."""
    return _set_cookie(response, users.create_eval_user(db, data))


@router.post("/signup", dependencies=[Depends(limit("users", 60))])
def signup(data: schemas.SignupIn, db: Db, response: Response) -> schemas.TokenOut:
    return _set_cookie(response, users.signup(db, data))


@router.post("/login", dependencies=[Depends(limit("login", 10))])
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


@router.get("/orders")
def history(user: Me, db: Db) -> list[schemas.OrderOut]:
    return orders.history(db, user)


@router.get("/orders/latest")
def latest(user: Me, db: Db) -> schemas.OrderOut:
    return orders.track(db, user)


@router.get("/orders/{order_id}")
def track(order_id: str, user: Me, db: Db) -> schemas.OrderOut:
    return orders.track(db, user, order_id)


@router.get("/orders/{order_id}/events")
def order_events(order_id: str, user: Me) -> StreamingResponse:
    """Live tracking (G3): pushes the order each time its status changes, until it ends."""
    user_id = user.id

    def current() -> schemas.OrderOut:
        with SessionLocal() as db:
            return orders.track(db, db.get_one(User, user_id), order_id)

    async def stream() -> AsyncIterator[str]:
        last = None
        # ponytail: polls the computed status every 3 s; a timer per status would avoid it.
        for _ in range(1200):  # at most an hour per connection; the browser reconnects
            order = await anyio.to_thread.run_sync(current)
            if order.status != last:
                last = order.status
                yield _sse({"type": "order", "order": order.model_dump(mode="json")})
            if order.status in ("DELIVERED", "CANCELLED"):
                return
            await anyio.sleep(3)

    current()  # NOT_FOUND before the stream starts, for another user's ID
    return StreamingResponse(stream(), media_type="text/event-stream")


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, user: Me, db: Db) -> schemas.OrderOut:
    return orders.cancel(db, user, order_id)


class ChatIn(BaseModel):
    chat_id: uuid.UUID
    message: str = Field(min_length=1, max_length=2000)


_llm: LLM | None = None
log = logging.getLogger(__name__)


def _rate_limited(exc: BaseException) -> bool:
    """True if every model hit its quota; the MCP client wraps errors in exception groups."""
    if isinstance(exc, RateLimitError):
        return True
    return isinstance(exc, BaseExceptionGroup) and any(_rate_limited(e) for e in exc.exceptions)


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, default=str)}\n\n"


@router.post("/chat", dependencies=[Depends(limit("chat", 12))])
def chat_turn(
    data: ChatIn,
    request: Request,
    user: Me,
    raw: Annotated[str | None, Depends(_raw_token)],
) -> StreamingResponse:
    """One Genie turn, streamed as server-sent events: text, tool calls and the cart."""
    global _llm
    _llm = _llm or LLM()
    llm, app, profile, user_id = _llm, request.app, users.profile(user).model_dump(), user.id

    def load() -> list[dict[str, Any]]:
        with SessionLocal() as db:
            return chat.load(db, user_id, data.chat_id)

    def save(messages: list[dict[str, Any]]) -> None:
        with SessionLocal() as db:
            chat.save(db, user_id, data.chat_id, messages)

    async def stream() -> AsyncIterator[str]:
        history = await anyio.to_thread.run_sync(load)
        new: list[dict[str, Any]] = []
        # Genie calls our own /mcp in-process, with the user's own token: same guardrails.
        http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            headers={"Authorization": f"Bearer {raw}"},
            timeout=60,
        )
        try:
            async with Client(
                streamable_http_client("http://localhost/mcp", http_client=http)
            ) as c:
                async for event in loop.run_turn(llm, c, profile, history, data.message, new):
                    yield _sse(event)
                yield _sse(await loop.cart_event(c))
        except Exception as exc:
            log.exception("chat turn failed")
            sorry = (
                "Genie's free AI model is busy right now. Your bill is saved; "
                "please try again in a minute."
                if _rate_limited(exc)
                else "Sorry, something went wrong on my side. Please try again."
            )
            new.append({"role": "assistant", "content": sorry})
            yield _sse({"type": "text", "text": sorry})
        finally:
            if new:
                await anyio.to_thread.run_sync(save, new)
        yield _sse({"type": "done"})

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.get("/chat/{chat_id}")
def chat_history(chat_id: uuid.UUID, user: Me, db: Db) -> list[dict[str, Any]]:
    """What the page showed: messages and tool notes, for a reload."""
    shown: list[dict[str, Any]] = []
    for m in chat.load(db, user.id, chat_id):
        if m.get("event"):
            shown.append(m["event"])
        elif m["role"] in ("user", "assistant") and m.get("content"):
            shown.append({"type": "text", "role": m["role"], "text": m["content"]})
    return shown
