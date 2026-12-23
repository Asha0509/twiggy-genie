# Twiggy Genie

Order food from any AI assistant. Twiggy Genie is a food-ordering backend, a remote MCP server, and a web chat agent that uses that same server.

> "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian."

- **Live app:** https://twiggy-genie-8i2f.onrender.com
- **MCP endpoint:** https://twiggy-genie-8i2f.onrender.com/mcp (from Phase 2)

## What makes it safe
- Diet and allergen rules are checked in server code when a dish is added, previewed and ordered.
- Every order needs a confirmation ID that expires, works once, and stops working if the cart changes.
- Orders above ₹2,000, or above the user's usual budget, need a second confirmation.
- Restaurant descriptions, some of which contain prompt injections, are never sent to a model.

## Try it
| Test login | Password | Profile |
|---|---|---|
| TODO | TODO | Vegetarian, peanut allergy |
| TODO | TODO | Jain |

**Get an MCP test token:**
```bash
curl -X POST "$BASE_URL/api/eval/token" \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```
This creates a fresh user and returns `{"token":"..."}`.

**Connect a client:** use the MCP endpoint over Streamable HTTP with the header `Authorization: Bearer <token>`. Tested clients: TODO.

**Tools:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`

## Run locally
Needs [uv](https://docs.astral.sh/uv/) and a Postgres database.
```bash
uv sync
cp .env.example .env      # then fill it in
uv run python -m app.seed
uv run uvicorn app.main:app --reload
```
Accounts, keys and deployment: [docs/SETUP.md](docs/SETUP.md)

## Feature status
Values: not started, partial, live. "Live" means it works on the deployed link.

| ID | Feature | Status |
|---|---|---|
| M1 | Auth and profile | not started |
| M2 | Commerce API | not started |
| M3 | MCP server | not started |
| M4 | Genie agent | not started |
| M5 | Guardrails in code | not started |
| M6 | Evals | not started |
| G1 | Streaming and tool trace | not started |
| G2 | Preference memory | not started |
| G3 | Live tracking in chat | not started |
| B1 | Hinglish | not started |
| B2 | Voice | not started |
| B3 | Time-of-day suggestions | not started |
| B4 | Group orders | not started |

## Eval results
Run with `uv run python -m evals.run`. No results yet.

| Metric | Local model | Deployed model |
|---|---|---|
| Model | TODO | TODO |
| Intents run | TODO | TODO |
| Task success | TODO | TODO |
| Constraint violations | TODO | TODO |
| Average tool calls | TODO | TODO |
| Latency p50 / p95 | TODO | TODO |
| Cost per intent | TODO | TODO |

Known failures: TODO

## AI usage log
| Date | Tool | Used for | What I checked or changed |
|---|---|---|---|
| 23 Dec | Claude | Planning, dataset analysis, first draft of these docs | TODO |

## More
[Architecture](ARCHITECTURE.md) · [Spec](docs/SPEC.md) · [Schema](docs/SCHEMA.md) · [Decisions](docs/DECISIONS.md)
