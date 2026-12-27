# Architecture

One FastAPI process serves three things: the REST API used by the web page, the MCP server at `/mcp`, and the page itself. Genie is not special: it is an MCP client of its own server, holding the user's token, so it passes through the same guardrails as any outside assistant.

```mermaid
flowchart LR
  subgraph Clients
    C1[Claude / ChatGPT / any MCP client]
    W[Genie web page<br/>plain JS]
    H[Hidden tests]
  end
  subgraph App[FastAPI on Render]
    MCP["/mcp<br/>8 tools, bearer auth"]
    API["/api<br/>REST + SSE"]
    AG["agent/<br/>loop, gate, constraints"]
    SV["services/<br/>users, catalog, cart, orders"]
    RU["rules.py<br/>pure functions"]
  end
  LLM[(Groq: gpt-oss-120b,<br/>qwen3.8 fallback)]
  DB[(Neon Postgres)]

  C1 -->|Bearer token| MCP
  H -->|POST /api/eval/token, then /mcp| MCP
  W -->|cookie| API
  API -->|/api/chat| AG
  AG -->|in-process HTTP, user's token| MCP
  AG <--> LLM
  MCP --> SV
  API --> SV
  SV --> RU
  SV --> DB
```

## Request paths
- **Outside assistant:** `POST /api/eval/token` (or a web login token) → `/mcp` with `Authorization: Bearer`. The token verifier hashes the token and looks it up; the tool reads the user from `get_access_token()`, never from an argument.
- **Genie:** the page posts to `/api/chat`; the route loads the stored chat, opens an MCP client to `/mcp` over an in-process ASGI transport with the user's own token, and streams server-sent events: text, tool notes and the cart. `app/agent/` never imports `app/services/`.
- **Tracking (G3):** `/api/orders/{id}/events` pushes the order whenever its computed status changes.

## Where each rule lives
| Rule | Code |
|---|---|
| Diet, allergens, city, closed | `rules.dish_block`, called by `catalog.block_for` at search, menu, add, preview, place |
| A request only tightens | `rules.stricter_diet`, allergen union in `block_for` |
| Confirmation ID | `orders._place`: user, unused, unexpired, cart version, under row locks |
| Second confirmation | `rules.needs_second_confirmation`; `place_order` returns a new ID, no order |
| Stated money limit | `preview_order(max_total)` → `OVER_LIMIT`; Genie adds it from the user's words (`constraints.py`) |
| No order without a yes (Genie) | `gate.py` |
| Descriptions never sent | not in any schema; tested over MCP |
| Order status | `rules.order_status`: computed from `placed_at`, ETA, clock and `ORDER_SPEED`; never stored |

## Data model
See [docs/SCHEMA.md](docs/SCHEMA.md) for every column.

```mermaid
erDiagram
  users ||--o{ tokens : has
  users ||--o{ carts : owns
  users ||--o{ orders : places
  users ||--o{ messages : has
  restaurants ||--o{ dishes : serves
  carts ||--o{ cart_items : contains
  carts ||--o{ previews : previewed_as
  previews ||--o| orders : becomes
```
Key invariants: one active cart per user (partial unique index); every cart change raises `version`; one order per preview (unique `orders.preview_id`); orders keep a frozen copy of their items.

## Trade-offs
| Choice | Why | Cost |
|---|---|---|
| Guardrails in services, checked three times | The profile, cart and restaurant can change between add, preview and place | A few extra queries per order |
| Genie through `/mcp`, not direct calls | One set of rules; the walkthrough can show Genie is just a client | An extra in-process HTTP hop per tool call |
| Stateless MCP transport, JSON responses | A free instance sleeps and restarts; no session to lose | No server-to-client notifications over MCP |
| Hard stated limit, soft profile budget | Sample intent 5 has a ₹400 budget but expects a second confirmation above ₹2,000, not a refusal | One more step for large orders |
| `is_open` decides, not `open_hours` | The dataset README names only `is_open`; tests may run at any hour | A restaurant "open" at 3 AM |
| Status computed, not stored | No background worker on a free host; always consistent | Polled every 3 s for the live tracker |
| Plain JS page, no framework | One chat, one bill, one tracker; no build step | DOM updates by hand |
| In-memory rate limits | One free instance | Reset on restart |
| Scripted model in tests | Tests must be fast, free and repeatable | Real-model behaviour is measured by evals instead |
