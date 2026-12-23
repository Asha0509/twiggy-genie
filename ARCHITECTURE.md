# Architecture

```mermaid
flowchart LR
  C[Claude Desktop, Cursor, MCP Inspector] -->|bearer token| M
  T[Contest hidden tests] -->|bearer token| M
  W[Web page: text and voice] -->|chat, streamed| A[Genie agent]
  W -->|login, profile, cart| R[REST API]
  F[Friends with a group link] --> R
  A -->|user's token| M[MCP server /mcp]
  A <--> L[LLM: Ollama locally, hosted when deployed]
  M --> S[Services]
  R --> S
  S --> D[rules.py]
  S --> P[(Postgres)]
```

One Python process serves all of it from one origin. The modules stay separate.

## The order flow
1. `add_to_cart` checks diet, allergens, city and that the restaurant is open.
2. `preview_order` checks again, freezes the items and total, and returns a confirmation ID.
3. The user sees the preview and says yes.
4. `place_order` locks the preview and cart, then checks owner, expiry, unused, cart version and the rules.
5. If the total is above ₹2,000 or the usual budget, it returns a second ID and waits for another yes.
6. The order is written and the ID is marked used, in one transaction.

## Two layers around the model
| Layer | Protects | How |
|---|---|---|
| Server: `rules.py`, `services/` | Every client | Database checks no prompt can change |
| Genie: `constraints.py`, `gate.py` | Our web chat | Code reads limits such as "under 300" from the user's words, and blocks `place_order` until the user says yes after the latest preview |

## Data model
See [docs/SCHEMA.md](docs/SCHEMA.md).

## Trade-offs
| Choice | Gain | Cost |
|---|---|---|
| Genie calls our own `/mcp` over HTTP | Web chat and outside clients share one tested path | Slightly slower |
| Stateless MCP, state in Postgres | Survives restarts | A DB read per request |
| Order status computed from time | No background timer to lose on restart | Fixed schedule |
| Tokens stored as hashes | Revocable, safe if the DB leaks | A DB lookup per request |
| Tables created at seed time, no migration tool | Less to maintain in a 5-day project | A schema change means resetting data |
| Descriptions never returned | Removes every injection in the dataset | None: they only repeat cuisine and city |

Choices with a fuller comparison are in [docs/DECISIONS.md](docs/DECISIONS.md).

## Known limits
- The server requires a preview, but cannot prove a human said yes inside someone else's client. Genie can, through its gate.
- `POST /api/eval/token` is open because the contest needs it. It only creates new, isolated users and is rate limited.
- Hosted free models have daily limits. When both providers are exhausted, Genie says so; the MCP server keeps working because it uses no LLM.

## What I would do next
TODO after the build.
