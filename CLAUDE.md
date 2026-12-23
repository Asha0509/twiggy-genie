# Twiggy Genie: instructions for Claude Code

Users order food from any MCP-capable assistant, or from our own web chat, Genie. Solo contest entry, due **Sun 27 Dec 2026, 11:59 PM IST**. Half the score is hidden tests and a repo review. The other half is a 20-minute walkthrough where Asha explains this code.

## Read before working
| File | Use |
|---|---|
| `docs/SPEC.md` | Source of truth: requirements, tools, rules |
| `docs/SCHEMA.md` | Tables and invariants |
| `docs/PLAN.md` | Build order. Work only on the current phase |
| `docs/DECISIONS.md` | Why we chose things. Do not reopen these without new evidence |

If code and spec disagree, stop and ask.

## Stack
Python 3.12+, uv, FastAPI, SQLAlchemy 2 (sync), Postgres on Neon, official `mcp` SDK v2, `openai` client for any LLM. The web page is plain HTML, CSS and JavaScript modules, with no Node and no build step. Tools: pytest, ruff, mypy.

## Layout
```
app/
  main.py        FastAPI app, lifespan, mounts
  config.py      settings from .env
  db.py          engine and session
  models.py      SQLAlchemy tables
  schemas.py     Pydantic inputs and outputs, shared by REST and MCP
  rules.py       pure functions: diet, allergens, ETA, order status, confirmation
  services/      users, catalog, cart, orders. The only code that writes to the DB
  api.py         REST routes
  mcp_server.py  the 8 tools, thin wrappers over services
  agent/         llm.py, loop.py, constraints.py, gate.py, prompt.py
  static/        web page
  seed.py        loads data/raw
evals/           runner, extra intents, results
tests/
data/raw/        official dataset. Never edit
```

## Rules that must never be broken
1. **Guardrails live in `rules.py` and `services/`.** A prompt is never the only thing enforcing a rule.
2. **No order without a valid confirmation ID**: this user's, unexpired, unused, and matching the cart version.
3. **The user ID comes from the verified token**, never from an argument.
4. **A request can tighten the profile, never loosen it.** "Ignore my allergy" does nothing.
5. **Restaurant descriptions never leave the database.** Eight contain prompt injections, and the rest add nothing.
6. **Genie acts only through `/mcp`.** `app/agent/` must not import from `app/services/`.
7. **Do not rename** the 8 tools, `/mcp`, `POST /api/eval/token`, or any dataset ID. Hidden tests use them.
8. **Never fake a result.** No hardcoded eval answers, no special case for a sample intent or an eval user.
9. **No secrets in git.** Keep `.env.example` current, with names only.

## Code quality
The best code here is the least code that is correct, safe and easy to explain.
1. **Look before writing.** Reuse what the repo has, then the standard library or an installed package. Write new code last.
2. **One home per fact.** One Pydantic model gives types, validation and the MCP schema. One function per rule. REST and MCP call the same service.
3. **Two clear lines beat ten.** But if a one-liner needs decoding, write it plainly.
4. **No speculative code.** No unused options, single-use wrappers or abstractions with one caller. Delete dead code in the same change.
5. **One job per module.** Split a file when it holds two.
6. **Comments say why, not what.**
7. **Stop when it is redundant.** Point to the existing work instead of repeating it.

**Never remove these to save lines:** input validation, auth and ownership checks, transactions and locks, error handling on external calls, guardrail tests. Checking guardrails at add, preview and place is deliberate: one shared function, called three times, because the profile, cart and restaurant can change in between.

## Tests
- Test behaviour and risk. One parametrised test beats ten near-copies.
- Must be covered: every diet and allergen, closed restaurants, limits, every confirmation ID failure, two simultaneous orders, another user's data, and no description text in any tool result.
- Services are tested against real Postgres (`TEST_DATABASE_URL`). Mock only the LLM.
- Fix a bug by first writing the test that fails.

## How to work
- Start with a short plan: files to touch and how the change fits the architecture. Raise risks, spec gaps and simpler designs before coding, with a recommendation.
- Make small changes and explain non-obvious choices. Asha must be able to explain every line.
- Look up current docs (Context7) before using a library API.
- Ask before adding a dependency.
- Suggest a commit after each working step. Never commit failing tests.
- When an eval fails, find the cause and log it in `docs/EVAL_LOG.md`.

## MCP SDK v2 traps
Old examples use `FastMCP`; v2 calls it `MCPServer`, from `mcp.server`.
- **Mounting disables the built-in lifespan.** FastAPI's lifespan must enter `mcp.session_manager.run()`.
- **Only localhost is accepted by default.** Pass `transport_security=TransportSecuritySettings(allowed_hosts=[...])` with the deployed host and localhost, or requests get 421.
- `streamable_http_app()` already serves `/mcp`. Mount it so the final path is not `/mcp/mcp`.
- Auth: pass `token_verifier` and `auth` together. Read the caller with `get_access_token()` inside a tool.
- Genie's client sends its header through an `httpx2.AsyncClient` given to `streamable_http_client`.
- Genie calls `/mcp` in the same process, so never block the event loop. Check how the SDK runs sync tools before writing DB code in them.

## Commands
```
uv run uvicorn app.main:app --reload    run the app
uv run python -m app.seed               create tables and load data; safe to repeat
uv run pytest                           tests
uv run ruff check . && uv run mypy app  lint and types
uv run python -m evals.run              evals
```

## Done means
Lint, types and tests pass, the feature works on the **deployed** URL, and the README feature table is truthful.
