"""Per-IP limits on the routes that create users or spend the model's free quota."""

import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request

# ponytail: in memory, so limits reset on restart and are per instance; fine for one free instance.
_hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def limit(name: str, per_minute: int) -> Callable[[Request], None]:
    def check(request: Request) -> None:
        # Render's proxy puts the caller's address first in X-Forwarded-For.
        forwarded = request.headers.get("x-forwarded-for", "")
        ip = forwarded.split(",")[0].strip() or (request.client.host if request.client else "?")
        hits = _hits[(name, ip)]
        now = time.monotonic()
        while hits and hits[0] < now - 60:
            hits.popleft()
        if len(hits) >= per_minute:
            raise HTTPException(429, "Too many requests. Please wait a minute.")
        hits.append(now)

    return check
