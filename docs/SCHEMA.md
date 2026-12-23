# Database schema

Postgres, matched to the real dataset. Money is whole rupees; times are `timestamptz`. Everything is `NOT NULL` unless marked `null`.

```mermaid
erDiagram
  users ||--o{ tokens : has
  users ||--o{ carts : owns
  users ||--o{ orders : places
  users ||--o{ messages : has
  restaurants ||--o{ dishes : serves
  carts ||--o{ cart_items : contains
  dishes ||--o{ cart_items : in
  carts ||--o{ previews : previewed_as
  previews ||--o| orders : becomes
```

## Users
**users**: `id` uuid PK · `email` null, unique · `password_hash` null · `name` · `address` · `city` · `lat` · `lng` · `diet` (veg, jain, eggetarian, nonveg) · `allergens` text[] · `budget` int null · `created_at`

The profile lives here because it is one-to-one. Eval users have no email or password. `lat` and `lng` are the city's centre, set when the user is created (SPEC §5).

**tokens**: `token_hash` PK · `user_id` FK · `expires_at` · `revoked_at` null

Used for web login (in an HttpOnly cookie), MCP clients and eval tokens. One mechanism, not three. Every token lasts 60 days.

## Catalogue
**restaurants**: `id` PK (R001) · `name` · `city` · `cuisine` · `description` · `lat` · `lng` · `rating` · `open_hours` · `is_open` · `price_band`

**dishes**: `id` PK (D0001) · `restaurant_id` FK · `name` · `veg_type` (veg, egg, nonveg) · `jain_friendly` · `spice_level` 0 to 5 · `allergens` text[] · `price` · `prep_minutes` · `rating`

`description` is stored only so tests can prove it never leaks. The dataset README says spice is 1 to 5, but the files also contain 0.

## Cart and order
**carts**: `id` uuid PK · `user_id` FK · `restaurant_id` FK null · `version` int · `is_active` bool

**cart_items**: `cart_id` FK · `dish_id` FK · `quantity` 1 to 50 · PK (`cart_id`, `dish_id`)

B4 (group orders) would add `carts.share_token` and `cart_items.added_by`. They are left out until B4 starts, because B4 is the first thing cut. Adding them then means running the seed again.

**previews**: `id` text PK, the confirmation ID · `user_id` FK · `cart_id` FK · `cart_version` · `items` jsonb · `total` · `eta_minutes` · `restrictions` jsonb · `is_second` bool · `expires_at` · `used_at` null

**orders**: `id` uuid PK · `user_id` FK · `restaurant_id` FK · `preview_id` FK unique · `items` jsonb · `total` · `eta_minutes` · `address` · `placed_at` · `cancelled_at` null

`items` is a frozen copy of ID, name, price and quantity, so later menu changes cannot alter an order.

## Chat
**messages**: `id` bigserial PK · `user_id` FK · `chat_id` uuid · `role` · `content` jsonb · `created_at`

## Invariants
1. One active cart per user: unique index on `carts(user_id) WHERE is_active`.
2. Every cart change increases `version` in the same transaction.
3. One order per preview: unique `orders.preview_id`.
4. `place_order` locks the preview and cart rows, so two simultaneous calls create one order.
5. Every query on user data filters by the authenticated user.
6. Status is computed, never stored.
7. The seed uses upserts, so repeating it is safe. It must end with 120 restaurants and 3,000 dishes.

## Indexes
`restaurants(city)` · `dishes(restaurant_id)` · `orders(user_id, placed_at)` · `messages(chat_id, id)`
