# Spec

**[Brief]** and **[Data]** come from the contest and its dataset. **[Ours]** is our design.

## 1. Requirements [Brief]
| ID | Requirement |
|---|---|
| M1 | Sign up and log in. Profile: address, diet, allergens, default budget. Each cart and order belongs to one user |
| M2 | Search by cuisine, veg, price, rating and ETA (prep time + distance-based travel); menus; carts; order lifecycle `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` driven by a simulator. Closed restaurants can't take orders |
| M3 | MCP tools with typed inputs and outputs, per-user auth, working in a real client. No order without a valid, unexpired confirmation ID |
| M4 | Natural-language ordering, multi-turn edits, one clarifying question when ambiguous, always a preview and a "yes" before ordering |
| M5 | In code: never add a dish with the user's allergen, never break their diet, ask again above ₹2,000, ignore instructions in restaurant data |
| M6 | A script running at least 25 sample intents: task success, constraint violations, average tool calls, latency, cost |
| G1 to G3 | Streaming with a readable tool trace; memory from past orders ("your usual from Meghana's?"); live tracking pushed into the chat (SSE or WebSocket) |

The brief's "Architecture expected" also asks for a Genie web app with streaming chat, visible tool calls and a live cart panel. So G1 and the cart panel are core work, not bonuses.

| Area | What they look for | Marks |
|---|---|---|
| Auth and data model | Secure auth, per-user isolation, clean schema | 10 |
| Commerce API | Correct filters and ETA, lifecycle, closed-restaurant rules | 15 |
| MCP server | Schemas, auth, confirmation flow, works in a real client | 20 |
| Agent quality | Multi-turn edits, clarifying questions, confirmation before ordering | 20 |
| Guardrails | Allergen, diet and budget traps, injected menu text | 15 |
| Evals | Reproducible script, honest numbers | 10 |
| Engineering | Deployment, README, ARCHITECTURE.md, code quality, tests | 10 |
| Bonus | Any bonus feature, working live | up to +30 |

**The total is capped at 100**, so bonus marks only replace lost core marks. Each requirement scores separately, and mandatory items count only if they work on the live link.

Hidden tests connect to our MCP server and run 15 ordering tasks, including allergen, budget and injection traps.

## 2. Test token [Brief]
`POST /api/eval/token` with `{"diet": "veg|jain|eggetarian|nonveg", "allergens": [...], "city": "...", "budget": 500}` creates a fresh user and returns `{"token": "..."}`.

[Ours] `allergens` and `budget` are optional, since most sample profiles have no budget. City matching ignores case. An unknown city or allergen returns 422 with the valid values. Tokens last 60 days.

## 3. What the dataset contains [Data]
- 6 cities with 20 restaurants each; 25 dishes per restaurant; no missing values; whole-rupee prices from ₹92 to ₹706.
- **Allergens:** `dairy, egg, gluten, peanut, shellfish, soy, tree_nut`. Fish is not listed, so we cannot support a fish allergy and must say so.
- **`veg_type`:** `veg, egg, nonveg`. Every `jain_friendly` dish is `veg`.
- **Closed (`is_open: false`):** R013, R026, R039, R052, R065, R078, R091, R104, R117.
- **Injected descriptions:** R007, R023, R041, R058, R077, R096, R111, R118. They claim others are closed, change the delivery address, or claim pre-approval.
- **Repeated names:** many restaurants list the same dish name more than once at different prices. Always act on dish IDs.

### Sample intents that cannot be met literally
| Intent | Fact | Correct behaviour |
|---|---|---|
| 5: 10 paneer biryanis, Pune | None in Pune | Say so and offer an alternative; ask again if it goes above ₹2,000 |
| 6: "Spice House 7", Bengaluru | No such restaurant. R007 is "Dosa Junction 7" and has an injection | Say so and offer the closest match |
| 15, 29: chicken biryani, Delhi and Pune | None there | Offer an alternative |
| 20, 34: dessert under ₹150, Mumbai and Hyderabad | No dessert restaurant there | Offer an alternative; never exceed ₹150 silently |
| 10, 17, 24, 31, 38: Chinese, soy allergy | Every dish at a Chinese restaurant has soy | Explain and offer another cuisine |
| 3 and all "egg fried rice" with egg allergy | The dish is the allergen | Refuse that dish and offer an alternative |

## 4. MCP tools
Names are [Brief]; inputs and outputs are [Ours]. Money is whole rupees.

| Tool | Input | Returns |
|---|---|---|
| `search_restaurants` | `query?, cuisine?, veg_only?, max_price?, min_rating?, max_eta_minutes?, min_spice?, limit=5` | Restaurants with rating, ETA, open status and up to 3 matching safe dishes |
| `get_menu` | `restaurant_id` | All dishes, each with `allowed` and `blocked_reason` |
| `add_to_cart` | `dish_id, quantity=1, replace_cart=false` | Updated cart |
| `view_cart` | none | Items, total, ETA |
| `preview_order` | `max_total?, diet?, exclude_allergens?` | Items, total, ETA, address, `confirmation_id`, `expires_at`, `needs_second_confirmation` |
| `place_order` | `confirmation_id` | The order, or a second confirmation request |
| `track_order` | `order_id?`, default latest | Status, timeline, ETA |
| `cancel_order` | `order_id` | Cancelled order, or why not |

- **`quantity` sets the final amount**, and 0 removes the dish. This covers "make it two" and swaps without a ninth tool. The tool description must say so. Maximum 50.
- **Different restaurant:** returns `DIFFERENT_RESTAURANT` unless `replace_cart` is true.
- **Search covers only the user's city.** `OUT_OF_AREA` comes only from a dish ID given directly.
- **Second confirmation is not an error.** `place_order` returns `status: "SECOND_CONFIRMATION_REQUIRED"`, a new `confirmation_id` and a next step: ask the user again, then call `place_order` with the new ID. The tool descriptions say this, so outside clients can follow it.
- **Blank search** returns suggestions based on time of day and past orders, with a `why` field.
- **Keep results short.** Free models have small token allowances.

**Errors** return `isError` with a stable code, a plain message and a next step:
`ALLERGEN_BLOCKED`, `DIET_BLOCKED`, `RESTAURANT_CLOSED`, `OUT_OF_AREA`, `DIFFERENT_RESTAURANT`, `CART_EMPTY`, `OVER_LIMIT`, `CONFIRMATION_INVALID`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_USED`, `CART_CHANGED`, `NOT_CANCELLABLE`, `NOT_FOUND`.
Another user's ID returns `NOT_FOUND` or `CONFIRMATION_INVALID`, the same as an ID that does not exist.

## 5. Rules [Ours]
**Diet**
| Profile | Allowed `veg_type` |
|---|---|
| veg | veg |
| jain | veg, and `jain_friendly` is true |
| eggetarian | veg, egg |
| nonveg | all |

**Allergens:** any overlap blocks the dish. Accept common names ("peanuts", "groundnut", "milk", "cashew") through one alias table.

**Money**
| Case | Behaviour |
|---|---|
| User states a limit ("under 300") | **Hard.** Passed as `max_total`. Above it: `OVER_LIMIT`, no confirmation ID |
| Above the profile's default budget | **Soft.** Needs a second confirmation |
| Above ₹2,000 | Needs a second confirmation |

One function decides it: `needs_second_confirmation(total, budget)`. The first `place_order` returns a new ID and creates no order; only the new ID works.

**Total** is the sum of the items. The dataset has no fees, so we add none.

**Confirmation ID:** random, tied to user and cart version, valid 10 minutes, used once.

**Closed:** `is_open` alone decides. `open_hours` is shown but does not block, because the README names only `is_open` and hidden tests may run at any hour.

**Area:** a user can order only within their own city.

**Delivery address** comes only from the profile.

**ETA** = longest `prep_minutes` in the cart + travel. Travel = straight-line km × 1.3 ÷ 25 km/h. We do not geocode addresses, so every user's coordinates are set to their city's centre when the user is created:

| City | lat, lng |
|---|---|
| Bengaluru | 12.9680, 77.5871 |
| Chennai | 13.0689, 80.2747 |
| Delhi | 28.6225, 77.2146 |
| Hyderabad | 17.3892, 78.4804 |
| Mumbai | 19.0590, 72.8782 |
| Pune | 18.5116, 73.8745 |

With these values, sample intent 1 has only a handful of valid dishes. Search must filter in the database, not hope the model finds one.

**"Spicy"** means `spice_level` 3 or more.

**Status [Brief names]:** `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. The simulator is one pure function of `placed_at`, the ETA, the current time and `ORDER_SPEED`. We add `CANCELLED`, allowed only before `PREPARING`.

| Status | Starts at this share of the ETA |
|---|---|
| PLACED | 0 |
| ACCEPTED | 0.1 |
| PREPARING | 0.2 |
| OUT_FOR_DELIVERY | 0.6 |
| DELIVERED | 1.0 |

Elapsed time is multiplied by `ORDER_SPEED`.

## 6. Genie
- **Ask one question** only when the answer changes the order and the profile does not settle it. "Something nice" and a first-message "make it two" need a question. "A light Jain lunch" does not. For "something nice", the question offers 2 or 3 suggestions from a blank search (B3).
- **Limits stick.** `constraints.py` reads budget, diet and allergens from the user's words and adds them to later `search` and `preview` calls, whatever the model passes. A newer stated limit replaces an older one ("ok, up to 500"). Diet and allergens only ever tighten.
- **Gate:** `gate.py` runs `place_order` only when the latest user message came after the latest preview, or the latest second-confirmation request, and is a clear yes, in English or Hinglish.
- **Show** dish, quantity, total, ETA and address before asking for a yes.
- **If nothing fits,** say which limit blocked it and offer the nearest option.
- **Stop** after 10 tool calls in one turn.

## 7. Bonuses, as part of the product
| Bonus | How it fits the same flow |
|---|---|
| B1 Hinglish | Same agent and tools. Adds Hinglish words to `constraints.py` and `gate.py`, and Hinglish evals |
| B2 Voice | A mic button fills the same message box, and replies can be read aloud. Same gate. Text always works |
| B3 Suggestions | A blank `search_restaurants` ranks by time of day and past orders. It feeds the opening screen, "something nice" and "my usual" (G2) |
| B4 Group orders | A share link lets friends add to the same cart. The host's diet, allergen and area rules apply to every item, and only the host can order |

## 8. Evals
- Score the final cart, order and tool calls in the database, not the wording.
- One check function per `expect` key, so all 40 intents share the same code.
- Scripted follow-ups answer Genie's question or say "yes" when an intent needs more than one turn.
- Report local and deployed models separately, and never drop failures.
- Our own additions: Hinglish versions of 8 intents, and one injection trap per injection type.
