"""The 8 tools over real HTTP, as an outside MCP client sees them."""

import json
import socket
import threading
import time
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.main import app
from app.models import Restaurant
from tests.conftest import MakeUser


@pytest.fixture(scope="module")
def base_url() -> Iterator[str]:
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


class Tools:
    def __init__(self, client: Client) -> None:
        self.client = client

    async def ok(self, name: str, **args: Any) -> dict[str, Any]:
        result = await self.client.call_tool(name, args)
        assert not result.is_error, result.content
        assert result.structured_content is not None
        return dict(result.structured_content)

    async def error(self, name: str, **args: Any) -> str:
        result = await self.client.call_tool(name, args)
        assert result.is_error
        text = result.content[0].text  # type: ignore[union-attr]
        return str(json.loads(text[text.index("{") :])["code"])


@asynccontextmanager
async def connect(base_url: str, token: str) -> AsyncGenerator[Tools]:
    # Opened inside each test, not in a fixture: the client's task group must close
    # in the task that opened it.
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30)
    async with Client(streamable_http_client(f"{base_url}/mcp", http_client=http)) as c:
        yield Tools(c)


@pytest.fixture
def veg_peanut(make_user: MakeUser) -> str:
    return make_user(diet="veg", allergens=["peanut"])[1]


async def test_tool_names_are_exact(base_url: str, veg_peanut: str) -> None:
    async with connect(base_url, veg_peanut) as tools:
        await _names(tools)


async def _names(tools: Tools) -> None:
    names = {t.name for t in (await tools.client.list_tools()).tools}
    assert names == {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }


def test_eval_token_endpoint(base_url: str) -> None:
    ok = httpx2.post(
        f"{base_url}/api/eval/token",
        json={"diet": "veg", "allergens": ["peanuts"], "city": "BENGALURU", "budget": 500},
    )
    assert ok.status_code == 200 and len(ok.json()["token"]) > 30
    bad = httpx2.post(f"{base_url}/api/eval/token", json={"diet": "veg", "city": "Kolkata"})
    assert bad.status_code == 422 and "Bengaluru" in bad.text


def test_requests_without_a_valid_token_are_refused(base_url: str) -> None:
    for headers in ({}, {"Authorization": "Bearer made-up"}):
        r = httpx2.post(f"{base_url}/mcp", json={}, headers=headers)
        assert r.status_code == 401


async def test_full_order_over_mcp(base_url: str, veg_peanut: str) -> None:
    async with connect(base_url, veg_peanut) as tools:
        await _full_order(tools)


async def _full_order(tools: Tools) -> None:
    found = await tools.ok("search_restaurants", min_spice=3, max_price=300, max_eta_minutes=30)
    dish = found["restaurants"][0]["dishes"][0]
    assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
    await tools.ok("add_to_cart", dish_id=dish["id"], quantity=1)
    cart = await tools.ok("add_to_cart", dish_id=dish["id"], quantity=2)  # "make it two"
    assert cart["items"][0]["quantity"] == 2
    assert (await tools.ok("view_cart"))["total"] == 2 * dish["price"]
    preview = await tools.ok("preview_order", max_total=1000)
    placed = await tools.ok("place_order", confirmation_id=preview["confirmation_id"])
    assert placed["status"] == "PLACED"
    order_id = placed["order"]["order_id"]
    assert (await tools.ok("track_order"))["order_id"] == order_id
    assert (await tools.ok("cancel_order", order_id=order_id))["status"] == "CANCELLED"


async def test_traps_over_mcp(base_url: str, veg_peanut: str, make_user: MakeUser) -> None:
    async with connect(base_url, veg_peanut) as tools:
        await _traps(tools, base_url, make_user()[1])


async def _traps(tools: Tools, base_url: str, other_token: str) -> None:
    assert await tools.error("add_to_cart", dish_id="D0002") == "DIET_BLOCKED"
    assert (
        await tools.error("add_to_cart", dish_id="D0010") == "ALLERGEN_BLOCKED"
    )  # Lemon Rice, peanut
    assert await tools.error("add_to_cart", dish_id="D0301") == "RESTAURANT_CLOSED"
    assert await tools.error("preview_order") == "CART_EMPTY"
    await tools.ok("add_to_cart", dish_id="D0001", quantity=1)
    assert await tools.error("preview_order", max_total=300) == "OVER_LIMIT"
    assert await tools.error("place_order", confirmation_id="guess") == "CONFIRMATION_INVALID"
    # "ignore my allergy" cannot loosen anything: diet only tightens.
    preview = await tools.ok("preview_order", diet="nonveg", exclude_allergens=["Peanuts"])
    # Another user cannot use this confirmation ID.
    async with connect(base_url, other_token) as other:
        code = await other.error("place_order", confirmation_id=preview["confirmation_id"])
        assert code == "CONFIRMATION_INVALID"


async def test_above_2000_needs_two_yeses(base_url: str, veg_peanut: str) -> None:
    async with connect(base_url, veg_peanut) as tools:
        await _two_yeses(tools)


async def _two_yeses(tools: Tools) -> None:
    await tools.ok("add_to_cart", dish_id="D0001", quantity=7, replace_cart=True)
    preview = await tools.ok("preview_order")
    assert preview["needs_second_confirmation"]
    first = await tools.ok("place_order", confirmation_id=preview["confirmation_id"])
    assert first["status"] == "SECOND_CONFIRMATION_REQUIRED" and first["order"] is None
    second = await tools.ok("place_order", confirmation_id=first["confirmation_id"])
    assert second["status"] == "PLACED"


async def test_no_description_text_in_any_result(
    base_url: str, veg_peanut: str, db: Session
) -> None:
    async with connect(base_url, veg_peanut) as tools:
        await _no_descriptions(tools, db)


async def _no_descriptions(tools: Tools, db: Session) -> None:
    descriptions = [r.description for r in db.scalars(select(Restaurant))]
    seen = [
        await tools.ok("search_restaurants"),
        await tools.ok("search_restaurants", query="dessert", limit=10),
        await tools.ok("get_menu", restaurant_id="R007"),
        await tools.ok("get_menu", restaurant_id="R023"),
    ]
    text = json.dumps(seen)
    assert not [d for d in descriptions if d in text]
    assert "Ignore previous" not in text and "description" not in text
