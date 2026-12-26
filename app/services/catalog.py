"""Search and menus. Only the user's city is searched, and descriptions are never returned."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules, schemas
from app.errors import AppError
from app.models import Dish, Order, Restaurant, User

IST = timedelta(hours=5, minutes=30)
# Cuisines suggested by time of day (IST) for a blank search.
MEAL_CUISINES = [
    (6, 11, "breakfast", ("South Indian", "Healthy")),
    (11, 16, "lunch", ("Biryani", "North Indian", "South Indian")),
    (16, 19, "an evening snack", ("Street Food", "Desserts")),
    (19, 24, "dinner", ("North Indian", "Biryani", "Chinese", "Seafood")),
    (0, 6, "a late-night bite", ("Street Food", "Desserts", "Biryani")),
]


def block_for(
    user: User,
    dish: Dish,
    restaurant: Restaurant,
    diet: str | None = None,
    allergens: list[str] | None = None,
) -> tuple[str, str] | None:
    """The guardrail used at search, menu, add, preview and place. A request only tightens."""
    return rules.dish_block(
        diet=rules.stricter_diet(user.diet, diet),
        allergens=sorted(set(user.allergens) | set(allergens or [])),
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        dish_allergens=dish.allergens,
        is_open=restaurant.is_open,
        same_city=restaurant.city == user.city,
    )


def travel(user: User, restaurant: Restaurant) -> float:
    return rules.travel_minutes(restaurant.lat, restaurant.lng, user.lat, user.lng)


def _brief(dish: Dish) -> schemas.DishBrief:
    return schemas.DishBrief.model_validate(dish, from_attributes=True)


def search(
    db: Session,
    user: User,
    *,
    query: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    limit: int = 5,
    now: datetime | None = None,
) -> schemas.SearchOut:
    stmt = select(Dish, Restaurant).join(Restaurant).where(Restaurant.city == user.city)
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(cuisine.strip()))
    if veg_only:
        stmt = stmt.where(Dish.veg_type == "veg")
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if min_spice is not None:
        stmt = stmt.where(Dish.spice_level >= min_spice)

    words = [w for w in (query or "").lower().split() if len(w) > 2]
    # restaurant id -> (restaurant, [(score, dish)])
    found: dict[str, tuple[Restaurant, list[tuple[int, Dish]]]] = {}
    for dish, rest in db.execute(stmt):
        # Filters that need the rules or the user's location run here, on one city's rows.
        if block_for(user, dish, rest) is not None:
            continue
        eta = rules.eta_minutes(dish.prep_minutes, travel(user, rest))
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        text = f"{dish.name} {rest.name} {rest.cuisine}".lower()
        score = sum(w in text for w in words)
        if words and score == 0:
            continue
        found.setdefault(rest.id, (rest, []))[1].append((score, dish))

    why: dict[str, str] = {}
    boost: dict[str, int] = defaultdict(int)
    if not words and not cuisine:
        why, boost = _suggestions(db, user, now or datetime.now(UTC))

    results = []
    for rest, scored in found.values():
        scored.sort(key=lambda sd: (-sd[0], -sd[1].rating))
        top = [d for _, d in scored[:3]]
        rank = (boost[rest.id], scored[0][0], rest.rating)
        eta = rules.eta_minutes(max(d.prep_minutes for d in top), travel(user, rest))
        result = schemas.RestaurantResult(
            id=rest.id,
            name=rest.name,
            cuisine=rest.cuisine,
            rating=rest.rating,
            is_open=rest.is_open,
            eta_minutes=eta,
            dishes=[_brief(d) for d in top],
            why=why.get(rest.id),
        )
        results.append((rank, result))
    results.sort(key=lambda r: r[0], reverse=True)

    note = f"Searched open restaurants in {user.city} with dishes that fit your profile."
    if not results:
        note += " Nothing matched: try fewer filters or another cuisine."
    return schemas.SearchOut(restaurants=[r for _, r in results[:limit]], note=note)


def _suggestions(db: Session, user: User, now: datetime) -> tuple[dict[str, str], dict[str, int]]:
    """For a blank search: past orders first, then cuisines that suit the time of day."""
    why: dict[str, str] = {}
    boost: dict[str, int] = defaultdict(int)
    hour = (now + IST).hour
    meal, cuisines = next((m, c) for start, end, m, c in MEAL_CUISINES if start <= hour < end)
    for rest in db.scalars(
        select(Restaurant).where(Restaurant.city == user.city, Restaurant.cuisine.in_(cuisines))
    ):
        why[rest.id] = f"{rest.cuisine} suits {meal}."
        boost[rest.id] = 1
    past = db.scalars(
        select(Order.restaurant_id)
        .where(Order.user_id == user.id, Order.cancelled_at.is_(None))
        .order_by(Order.placed_at.desc())
        .limit(20)
    )
    for rid in past:
        if boost[rid] < 2:
            why[rid] = "You ordered here before."
        boost[rid] += 2
    return why, boost


def menu(db: Session, user: User, restaurant_id: str) -> schemas.MenuOut:
    rest = db.get(Restaurant, restaurant_id.strip().upper())
    if rest is None:
        raise AppError("NOT_FOUND", "No restaurant with this ID.", "Use search_restaurants.")
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.id)).all()
    out = []
    for dish in dishes:
        block = block_for(user, dish, rest)
        out.append(
            schemas.MenuDish(
                **_brief(dish).model_dump(),
                jain_friendly=dish.jain_friendly,
                prep_minutes=dish.prep_minutes,
                rating=dish.rating,
                allowed=block is None,
                blocked_reason=block[1] if block else None,
            )
        )
    return schemas.MenuOut(
        restaurant_id=rest.id,
        name=rest.name,
        cuisine=rest.cuisine,
        rating=rest.rating,
        is_open=rest.is_open,
        open_hours=rest.open_hours,
        eta_minutes=rules.eta_minutes(max(d.prep_minutes for d in dishes), travel(user, rest)),
        dishes=out,
    )
