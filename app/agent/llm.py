"""One streaming chat step against any OpenAI-compatible model, with fallback models."""

import asyncio
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from openai import APIError, AsyncOpenAI

from app.config import settings

# Free tiers allow about 40 requests a minute per model (NVIDIA), and a turn makes
# several steps back to back. ponytail: one gap per model per process; fine for one instance.
MIN_GAP = 1.6


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON text, as the model wrote it


def _reasoning(model: str, base_url: str) -> dict[str, Any]:
    """Keep reasoning models short and private: free tiers count their hidden tokens too."""
    # Groq-only option (NVIDIA rejects it); otherwise Groq's Qwen streams reasoning into the reply.
    if "qwen" in model and "groq" in base_url:
        return {"extra_body": {"reasoning_format": "hidden"}}
    if "gpt-oss" in model:  # ordering food needs little deliberation
        return {"reasoning_effort": "low"}
    return {}


class LLM:
    def __init__(self) -> None:
        def client(url: str, key: str) -> AsyncOpenAI:
            # No retries: on a free tier a 429 lasts a minute, so the next model is faster.
            return AsyncOpenAI(base_url=url, api_key=key, timeout=60, max_retries=0)

        # Comma-separated lists: free tiers limit each model separately, so each is a fallback.
        main = client(settings.llm_base_url, settings.llm_api_key)
        self.models = [(main, m.strip()) for m in settings.llm_model.split(",") if m.strip()]
        if settings.llm_fallback_base_url:
            # The fallback is often another model on the same provider, so it can reuse the key.
            key = settings.llm_fallback_api_key or settings.llm_api_key
            fallback = client(settings.llm_fallback_base_url, key)
            for model in settings.llm_fallback_model.split(","):
                if model.strip():
                    self.models.append((fallback, model.strip()))
        self.last_call = {model: 0.0 for _, model in self.models}
        self.locks = {model: asyncio.Lock() for _, model in self.models}

    async def _wait_turn(self, model: str) -> None:
        async with self.locks[model]:
            wait = self.last_call[model] + MIN_GAP - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self.last_call[model] = time.monotonic()

    async def step(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | list[ToolCall]]:
        """Yield text as it arrives, then one list of tool calls (empty when the reply is done)."""
        for i, (client, model) in enumerate(self.models):
            started = False
            try:
                await self._wait_turn(model)
                stream = await client.chat.completions.create(
                    model=model,
                    messages=messages,  # type: ignore[arg-type]
                    tools=tools,  # type: ignore[arg-type]
                    stream=True,
                    temperature=0.2,
                    **_reasoning(model, str(client.base_url)),
                )
                calls: dict[int, ToolCall] = {}
                async for chunk in stream:  # type: ignore[union-attr]
                    if not chunk.choices:
                        continue
                    delta = chunk.choices[0].delta
                    if delta.content:
                        started = True
                        yield delta.content
                    for tc in delta.tool_calls or []:
                        # Some providers omit the index when each call arrives whole.
                        index = tc.index if tc.index is not None else len(calls)
                        call = calls.setdefault(index, ToolCall("", "", ""))
                        call.id = tc.id or call.id
                        if tc.function:
                            call.name += tc.function.name or ""
                            call.arguments += tc.function.arguments or ""
                yield [
                    ToolCall(c.id or f"call_{n}", c.name, c.arguments or "{}")
                    for n, c in sorted(calls.items())
                ]
                return
            except APIError:
                # Fall back only if nothing reached the user yet, so no reply is said twice.
                if started or i == len(self.models) - 1:
                    raise
