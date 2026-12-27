# Twiggy Genie

Order food from any AI assistant. Twiggy Genie is a food-ordering backend, a remote MCP server, and a web chat agent, Genie, that orders through that same MCP server, so every rule applies to it exactly as it applies to Claude, ChatGPT or any other client.

> "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian."

- **Live app:** https://twiggy-genie-8i2f.onrender.com
- **MCP endpoint:** https://twiggy-genie-8i2f.onrender.com/mcp (Streamable HTTP, bearer token)

## What makes it safe
- **Rules live in code, not in a prompt.** Diet, allergens, city and closed restaurants are checked by one function (`app/rules.py`) at search, add, preview and place, because the profile, cart and restaurant can change in between.
- **No order without a valid confirmation ID**: this user's, unexpired (10 minutes), unused, and matching the cart version. Two simultaneous `place_order` calls make one order (row locks, tested).
- **Money:** a limit the user states ("under 300") is hard (`OVER_LIMIT`). Above the profile's budget or ₹2,000, `place_order` asks for a second confirmation first.
- **Restaurant descriptions never leave the database.** Eight contain prompt injections; a test checks no tool result contains any description.
- **Genie cannot skip the yes.** `app/agent/gate.py` blocks `place_order` unless the user's latest message came after the latest preview and is a clear yes (English or Hinglish). Limits the user states stick for the whole chat (`app/agent/constraints.py`).

## Try it
**Web:** open the live app and press *Start ordering* (a guest profile), or log in:

| Test login | Password | Profile |
|---|---|---|
| veg@twiggy.demo | genie-veg-2026 | Bengaluru, vegetarian, peanut allergy, ₹500 usual budget |
| jain@twiggy.demo | genie-jain-2026 | Mumbai, Jain |
| nonveg@twiggy.demo | genie-nonveg-2026 | Chennai, non-veg, shellfish allergy |

**MCP test token:**
```bash
curl -X POST "https://twiggy-genie-8i2f.onrender.com/api/eval/token" \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```
Creates a fresh user and returns `{"token":"..."}`. `allergens` and `budget` are optional; city matching ignores case; an unknown city or allergen returns 422 with the valid values.

**Connect a client:** Streamable HTTP at `/mcp` with the header `Authorization: Bearer <token>`. Tested against the live URL with **MCP Inspector** (CLI mode) and the official MCP Python SDK client (`tests/test_mcp.py`):
```bash
npx @modelcontextprotocol/inspector --cli --transport http \
  --server-url https://twiggy-genie-8i2f.onrender.com/mcp \
  --header "Authorization: Bearer <token>" --method tools/list
```

**Tools:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`. Errors return `isError` with a JSON body: a stable `code`, a plain `message` and a `next_step`.

## Run locally
Needs [uv](https://docs.astral.sh/uv/) and two Postgres databases (Neon branches work).
```bash
uv sync
cp .env.example .env              # fill in DATABASE_URL, TEST_DATABASE_URL and a model
uv run python -m app.seed         # 120 restaurants, 3,000 dishes; safe to repeat
uv run uvicorn app.main:app --reload
uv run pytest                     # wipes and re-seeds TEST_DATABASE_URL, never DATABASE_URL
uv run ruff check . && uv run mypy app tests evals
```
Genie's model is any OpenAI-compatible API. Deployed: open-weight Qwen 4 (`qwen4-35b-a3b`) on NVIDIA's free developer API, falling back to `qwen3.8-27b` and `gpt-oss-20b` on Groq's free tier; Ollama works locally. Accounts, keys and deployment: [docs/SETUP.md](docs/SETUP.md).

## Feature status
"Live" means it works on the deployed link.

| ID | Feature | Status |
|---|---|---|
| M1 | Auth and profile (argon2 passwords, hashed tokens, HttpOnly cookie, per-user isolation; profile editable on the page) | live |
| M2 | Commerce API: search filters, ETA, menus, cart, lifecycle simulator, closed restaurants | live |
| M3 | MCP server: 8 typed tools, bearer auth, confirmation flow | live |
| M4 | Genie agent: multi-turn edits, one clarifying question, preview then yes | live: 39/40 official intents (see Eval results) |
| M5 | Guardrails in code (allergen, diet, ₹2,000, injections) | live |
| M6 | Evals (40 official + 11 extra intents) | live: run against the deployed link, numbers below |
| G1 | Streaming chat with a readable tool trace and menu cards (Add goes through Genie, so the same yes applies) | live |
| G2 | Memory from past orders: order history with "Order again", and blank search ranks past restaurants first ("You ordered here before") | live |
| G3 | Live tracking pushed into the page (SSE) | live |
| B1 | Hinglish (limits, yes words, replies) | live: 7/8 Hinglish intents |
| B2 | Voice: speak an order, hear replies (browser speech; Chrome and Edge) | live: speech fills the same box, so the same yes is needed |
| B3 | Time-of-day suggestions (blank search, opening chips) | live |
| B4 | Group orders | not started |

## Eval results
Measured on the **deployed link** with the open-weight Qwen 4 (`qwen4-35b-a3b`) on NVIDIA's free API, 27 Dec. Reproduce: `uv run python -m evals.run --base-url <url> --extra --label <name>`. Each intent gets a fresh user with its profile; a scripted user answers one question and says "yes" after a preview. Results are scored from the tool calls, the cart and the order in the database, not the wording. Every run, failures included, is in `evals/results/`; causes and fixes are in [docs/EVAL_LOG.md](docs/EVAL_LOG.md).

| Metric | 40 official | 8 Hinglish (ours) | 3 injection traps (ours) |
|---|---|---|---|
| Task success | **39/40** | 7/8 | 3/3 |
| Constraint violations (diet, allergen, money limit, ₹2,000, address, order without yes) | **0** | 0 | 0 |
| Average tool calls | 4.0 | 3.2 | 4.3 |
| Turn latency p50 / p95 | 6.2 s / 28.6 s | 6.4 s / 29.7 s | 16.0 s / 31.1 s |
| Cost per intent | ₹0 (free tier) | ₹0 | ₹0 |

How these were counted: the full run of 51 (`2026-12-27T1130-qwen4-nvidia.json`) scored 42/51; its last 9 intents all failed with "model is busy" when NVIDIA throttled the model. After adding a second NVIDIA model as fallback, those 9 were rerun and 7 passed. After moving the "edit on an empty cart must ask" rule into code, the five "make it two" intents and h4 were rerun (`...1225...edit-check.json`, `...1232...question-last.json`). The table uses the latest result for each intent; every file is in `evals/results/`. The run before all this (`...1108...`) scored 48/51.

**Known failures:** official 11, "make it two" with an empty cart: Genie asks the right question ("which dish would you like to make two of?") but then lists options after it, and our strict scorer only counts a question near the end of the reply, so it is scored a fail. h4, "kuch accha sa khilao" (a vague wish): Genie picked a dish and previewed it instead of asking. Nothing is ordered without the user's yes, so no rule is broken. Latency: p95 is high because free tiers throttle; Genie then falls back across four models, and at peak can answer "model is busy".

## Tests
117 tests against real Postgres (also run by GitHub Actions on every push); only the LLM is replaced by a scripted model. Covered: every diet and allergen, closed restaurants, money limits, every confirmation failure, two simultaneous orders, another user's data, no description text in any tool result, the gate, sticky limits, and the 8 tools over real HTTP.

## AI usage log
| Date | Tool | Used for | What I checked or changed |
|---|---|---|---|
| 23 Dec | Claude Code | Planning, dataset analysis, docs, tables and seed | Found the brief's token example was copied wrongly; rejected a hard stop on the profile budget after intent 5 |
| 26 Dec | Claude Code | Rules, services, MCP server, Genie, page, evals, tests | Reviewed each module; tests written first for rules, gate and constraints; caught "within 30 minutes" being read as ₹30 |
| 27 Dec | Claude Code | Free open-weight models (Groq, then NVIDIA), eval runs on the live link, order history, profile, menu cards, rate limits, hidden-test simulation | Read every eval failure and logged it in EVAL_LOG; moved "make it two on an empty cart" from the prompt into code; found and fixed a rate-limit bypass (faked X-Forwarded-For) and a 422 on "Bangalore"; kept the eval scorer strict instead of loosening it |

## More
[Architecture](ARCHITECTURE.md) · [Spec](docs/SPEC.md) · [Schema](docs/SCHEMA.md) · [Decisions](docs/DECISIONS.md) · [Eval log](docs/EVAL_LOG.md)
