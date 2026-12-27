"""One chat turn: the model picks tools, Genie runs them through /mcp as the user.

Genie never imports the services: it is an MCP client like any other, so the server's
guardrails apply to it exactly as they apply to outside assistants.
"""

import json
from collections.abc import AsyncIterator
from typing import Any

from mcp import Client

from app.agent.constraints import Constraints
from app.agent.gate import Gate, is_edit
from app.agent.llm import LLM
from app.agent.prompt import system_prompt

MAX_TOOL_CALLS = 10
# What the model sees of a stored message. "gate" and "event" are our own bookkeeping.
MODEL_KEYS = {"role", "content", "tool_calls", "tool_call_id"}
ASK_WHICH_DISH = json.dumps(
    {
        "code": "NOTHING_TO_EDIT",
        "message": "The cart is empty, so there is nothing to change.",
        "next_step": "Ask the user which dish they mean. Do not pick one for them.",
    }
)
NOT_CONFIRMED = json.dumps(
    {
        "code": "USER_CONFIRMATION_NEEDED",
        "message": "The user has not said yes to the latest preview yet.",
        "next_step": "Show the preview and ask the user to confirm. Do not call place_order now.",
    }
)

Event = dict[str, Any]


def simple_schema(schema: Any) -> Any:
    """The tool schema in the plain subset every provider accepts.

    Optional fields arrive as anyOf [X, null]; free model APIs (Gemini's OpenAI layer, small
    local models) handle a plain X better. Titles and defaults add nothing for the model.
    """
    if isinstance(schema, list):
        return [simple_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    options = schema.get("anyOf")
    if options:
        real = [o for o in options if o.get("type") != "null"]
        if len(real) == 1:
            merged = {**real[0], **{k: v for k, v in schema.items() if k not in ("anyOf",)}}
            return simple_schema(merged)
    return {k: simple_schema(v) for k, v in schema.items() if k not in ("title", "default")}


def gate_state(history: list[dict[str, Any]]) -> bool:
    """Whether a preview or second confirmation request is waiting for the user's answer."""
    pending = False
    for msg in history:
        mark = msg.get("gate")
        if mark == "pending":
            pending = True
        elif mark == "closed":
            pending = False
    return pending


def _for_model(history: list[dict[str, Any]], keep: int = 24) -> list[dict[str, Any]]:
    """Recent messages without our own bookkeeping, cut at a user message so tool calls pair up."""
    recent = history[-keep:]
    while recent and recent[0].get("role") != "user":
        recent = recent[1:]
    return [{k: v for k, v in m.items() if k in MODEL_KEYS} for m in recent]


async def run_turn(
    llm: LLM,
    client: Client,
    profile: dict[str, Any],
    history: list[dict[str, Any]],
    user_text: str,
    new_messages: list[dict[str, Any]],
) -> AsyncIterator[Event]:
    """Stream events for one user message. Messages to store are appended to new_messages."""
    constraints = Constraints()
    for msg in history:
        if msg.get("role") == "user":
            constraints.update(msg.get("content") or "")
    constraints.update(user_text)
    first_message = not any(m.get("role") == "user" for m in history)
    cart_empty = False
    if first_message and is_edit(user_text):
        cart = await client.call_tool("view_cart", {})
        cart_empty = not (cart.structured_content or {}).get("items")
    gate = Gate(gate_state(history), user_text, first_message, cart_empty)

    listed = await client.list_tools()
    tools = [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": simple_schema(t.input_schema),
            },
        }
        for t in listed.tools
    ]

    def remember(msg: dict[str, Any]) -> None:
        new_messages.append(msg)

    remember({"role": "user", "content": user_text})
    calls_made = 0
    nudged = False
    while True:
        messages = [
            {"role": "system", "content": system_prompt(profile, constraints.describe())},
            *_for_model(history + new_messages),
            *([{"role": "system", "content": "Now reply to the user."}] if nudged else []),
        ]
        text = ""
        calls = []
        async for piece in llm.step(messages, tools):
            if isinstance(piece, str):
                text += piece
                yield {"type": "text", "text": piece}
            else:
                calls = piece
        if not calls and not text.strip() and not nudged:
            # Some models end a turn silently after a tool result; ask once for the reply.
            nudged = True
            continue
        if not calls:
            remember({"role": "assistant", "content": text})
            return
        remember(
            {
                "role": "assistant",
                "content": text or None,
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.name, "arguments": c.arguments},
                    }
                    for c in calls
                ],
            }
        )
        for call in calls:
            calls_made += 1
            if calls_made > MAX_TOOL_CALLS:
                content, mark, event = '{"code": "TOO_MANY_STEPS"}', None, None
            else:
                content, mark, event = await _run_tool(
                    client, call.name, call.arguments, constraints, gate
                )
            tool_msg: dict[str, Any] = {"role": "tool", "tool_call_id": call.id, "content": content}
            if mark:
                tool_msg["gate"] = mark
            if event:
                tool_msg["event"] = event  # lets the page redraw the tool note after a reload
            remember(tool_msg)
            if event:
                yield event
        if calls_made >= MAX_TOOL_CALLS:
            stop = (
                "I took too many steps on that. Could you tell me a bit more about what you'd like?"
            )
            remember({"role": "assistant", "content": stop})
            yield {"type": "text", "text": stop}
            return


async def _run_tool(
    client: Client, name: str, raw_args: str, constraints: Constraints, gate: Gate
) -> tuple[str, str | None, Event | None]:
    """Run one tool call. Returns the text for the model, a gate mark and an event for the page."""
    try:
        args = json.loads(raw_args or "{}")
        if not isinstance(args, dict):
            raise ValueError
    except ValueError:
        return (
            '{"code": "BAD_ARGUMENTS", "message": "Arguments must be a JSON object."}',
            None,
            None,
        )
    args = constraints.apply(name, args)

    if name == "add_to_cart" and gate.ask_which_dish:
        return (ASK_WHICH_DISH, None, None)

    if name == "place_order" and not gate.open:
        return (
            NOT_CONFIRMED,
            None,
            {
                "type": "tool",
                "name": name,
                "args": args,
                "ok": False,
                "result": "waiting for your yes",
            },
        )

    result = await client.call_tool(name, args)
    data = result.structured_content
    if result.is_error or data is None:
        text = " ".join(getattr(c, "text", "") for c in result.content)
        return text, None, {"type": "tool", "name": name, "args": args, "ok": False, "result": text}

    mark = None
    if name == "preview_order":
        gate.close()
        mark = "pending"
    elif name == "place_order":
        gate.close()
        mark = "pending" if data.get("status") == "SECOND_CONFIRMATION_REQUIRED" else "closed"
    event: Event = {"type": "tool", "name": name, "args": args, "ok": True, "result": data}
    return json.dumps(data, separators=(",", ":"), default=str), mark, event


async def cart_event(client: Client) -> Event:
    """The cart as it is after the turn, for the live cart panel."""
    result = await client.call_tool("view_cart", {})
    return {"type": "cart", "cart": result.structured_content}
