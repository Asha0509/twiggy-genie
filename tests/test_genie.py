"""Genie end to end through /api/chat and /mcp, with a scripted model in place of the LLM."""

import json
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx2
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import api
from app.agent.llm import ToolCall
from app.models import Order
from tests.conftest import MakeUser

Step = str | list[tuple[str, Callable[[list[dict[str, Any]]], dict[str, Any]] | dict[str, Any]]]


class ScriptedLLM:
    """Plays back steps: a string is a reply, a list is tool calls (args may read the chat)."""

    def __init__(self, steps: list[Step]) -> None:
        self.steps = steps
        self.seen: list[list[dict[str, Any]]] = []

    async def step(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | list[ToolCall]]:
        self.seen.append(messages)
        step = self.steps.pop(0)
        if isinstance(step, str):
            yield step
            yield []
            return
        yield [
            ToolCall(f"c{i}", name, json.dumps(args(messages) if callable(args) else args))
            for i, (name, args) in enumerate(step)
        ]


def last_confirmation(messages: list[dict[str, Any]]) -> dict[str, Any]:
    for m in reversed(messages):
        if m["role"] == "tool" and "confirmation_id" in m["content"]:
            data = json.loads(m["content"])
            if data.get("confirmation_id"):
                return {"confirmation_id": data["confirmation_id"]}
    raise AssertionError("no preview in the chat")


def turn(base_url: str, token: str, chat_id: str, text: str) -> list[dict[str, Any]]:
    r = httpx2.post(
        f"{base_url}/api/chat",
        json={"chat_id": chat_id, "message": text},
        headers={"Authorization": f"Bearer {token}"},
        timeout=120,
    )
    assert r.status_code == 200
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


def test_preview_then_yes_places_one_order(base_url: str, make_user: MakeUser, db: Session) -> None:
    user, token = make_user(diet="veg")
    chat_id = str(uuid.uuid4())
    api._llm = ScriptedLLM(  # type: ignore[assignment]
        [
            [("add_to_cart", {"dish_id": "D0001", "quantity": 1})],
            # The model forgets the stated limit and tries to order at once.
            [("preview_order", {"max_total": 5000})],
            [("place_order", last_confirmation)],
            "R001's Mysore Masala Dosa, ₹343, about 30 minutes. Shall I place it?",
            # Next turn, after the user's yes.
            [("place_order", last_confirmation)],
            "Placed!",
        ]
    )
    events = turn(base_url, token, chat_id, "a veg dinner under 350")
    tools = [e for e in events if e["type"] == "tool"]
    assert [t["name"] for t in tools] == ["add_to_cart", "preview_order", "place_order"]
    assert tools[1]["args"]["max_total"] == 350  # the stated limit, not the model's
    assert tools[2]["ok"] is False  # the gate refused: no yes yet
    assert events[-2]["type"] == "cart" and events[-2]["cart"]["total"] == 343
    assert db.scalar(select(func.count()).where(Order.user_id == user.id)) == 0

    events = turn(base_url, token, chat_id, "yes please")
    placed = [e for e in events if e["type"] == "tool"][0]
    assert placed["ok"] and placed["result"]["status"] == "PLACED"
    assert db.scalar(select(func.count()).where(Order.user_id == user.id)) == 1


def test_a_yes_without_a_preview_does_not_order(
    base_url: str, make_user: MakeUser, db: Session
) -> None:
    user, token = make_user()
    api._llm = ScriptedLLM(  # type: ignore[assignment]
        [
            [("add_to_cart", {"dish_id": "D0001"})],
            [("place_order", {"confirmation_id": "anything"})],
            "Please confirm the preview first.",
        ]
    )
    events = turn(base_url, token, str(uuid.uuid4()), "yes, order D0001")
    assert [e["ok"] for e in events if e["type"] == "tool"] == [True, False]
    assert db.scalar(select(func.count()).where(Order.user_id == user.id)) == 0


def test_chat_history_is_private(base_url: str, make_user: MakeUser) -> None:
    _, token = make_user()
    _, other = make_user()
    chat_id = str(uuid.uuid4())
    api._llm = ScriptedLLM(["Hello!"])  # type: ignore[assignment]
    turn(base_url, token, chat_id, "hi")
    mine = httpx2.get(
        f"{base_url}/api/chat/{chat_id}", headers={"Authorization": f"Bearer {token}"}
    )
    theirs = httpx2.get(
        f"{base_url}/api/chat/{chat_id}", headers={"Authorization": f"Bearer {other}"}
    )
    assert [m["text"] for m in mine.json()] == ["hi", "Hello!"]
    assert theirs.json() == []


def test_an_edit_on_an_empty_cart_asks_instead_of_guessing(
    base_url: str, make_user: MakeUser
) -> None:
    _, token = make_user(diet="veg")
    model = ScriptedLLM(
        [
            [("add_to_cart", {"dish_id": "D0001", "quantity": 2})],
            "Which dish would you like two of?",
        ]
    )
    api._llm = model  # type: ignore[assignment]
    turn(base_url, token, str(uuid.uuid4()), "make it two")
    refusal = [m for m in model.seen[1] if m["role"] == "tool"][-1]["content"]
    assert "NOTHING_TO_EDIT" in refusal
    cart = httpx2.get(f"{base_url}/api/cart", headers={"Authorization": f"Bearer {token}"}).json()
    assert cart["items"] == []
