"""Pure rule functions (SPEC §5). No database, no clock: callers pass everything in."""

import math
from datetime import datetime, timedelta

CITY_CENTRES = {
    "Bengaluru": (12.9680, 77.5871),
    "Chennai": (13.0689, 80.2747),
    "Delhi": (28.6225, 77.2146),
    "Hyderabad": (17.3892, 78.4804),
    "Mumbai": (19.0590, 72.8782),
    "Pune": (18.5116, 73.8745),
}

ALLERGENS = ("dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut")
# One alias table, so "groundnut" and "milk" block the same dishes as the dataset's names.
ALLERGEN_ALIASES = {
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "milk": "dairy",
    "lactose": "dairy",
    "eggs": "egg",
    "wheat": "gluten",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "soya": "soy",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "nuts": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "walnut": "tree_nut",
    "pistachio": "tree_nut",
}

# Least strict first. Each diet allows a subset of the one before it.
DIETS = ("nonveg", "eggetarian", "veg", "jain")
_ALLOWED_VEG_TYPES = {
    "nonveg": {"veg", "egg", "nonveg"},
    "eggetarian": {"veg", "egg"},
    "veg": {"veg"},
    "jain": {"veg"},
}

SECOND_CONFIRMATION_ABOVE = 2000
SPICY_FROM = 3

STATUSES = (  # name, share of the ETA at which it starts
    ("PLACED", 0.0),
    ("ACCEPTED", 0.1),
    ("PREPARING", 0.2),
    ("OUT_FOR_DELIVERY", 0.6),
    ("DELIVERED", 1.0),
)
CANCELLABLE = {"PLACED", "ACCEPTED"}


# Old and common names people (and tests) still use for the dataset's six cities.
CITY_ALIASES = {
    "bangalore": "Bengaluru",
    "bombay": "Mumbai",
    "madras": "Chennai",
    "new delhi": "Delhi",
}


def match_city(city: str) -> str | None:
    key = city.strip().lower()
    key = CITY_ALIASES.get(key, key).lower()
    return next((c for c in CITY_CENTRES if c.lower() == key), None)


def normalize_allergens(names: list[str]) -> list[str]:
    """Map common names to the dataset's. Raises ValueError on a name we cannot support."""
    out = set()
    for name in names:
        key = name.strip().lower().replace("-", " ")
        key = ALLERGEN_ALIASES.get(key, key.replace(" ", "_"))
        if key not in ALLERGENS:
            raise ValueError(f"Unknown allergen {name!r}. Supported: {', '.join(ALLERGENS)}")
        out.add(key)
    return sorted(out)


def stricter_diet(a: str, b: str | None) -> str:
    """A request can tighten the diet, never loosen it."""
    if b is None:
        return a
    return max(a, b, key=DIETS.index)


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    return veg_type in _ALLOWED_VEG_TYPES[diet] and (diet != "jain" or jain_friendly)


def dish_block(
    *,
    diet: str,
    allergens: list[str],
    veg_type: str,
    jain_friendly: bool,
    dish_allergens: list[str],
    is_open: bool,
    same_city: bool,
) -> tuple[str, str] | None:
    """The one check every dish passes at add, preview and place: (code, reason) or None."""
    if not same_city:
        return "OUT_OF_AREA", "This restaurant does not deliver to your city."
    if not is_open:
        return "RESTAURANT_CLOSED", "This restaurant is closed and cannot take orders."
    if not diet_allows(diet, veg_type, jain_friendly):
        return "DIET_BLOCKED", f"This dish is {veg_type}; your diet is {diet}."
    hit = sorted(set(allergens) & set(dish_allergens))
    if hit:
        return "ALLERGEN_BLOCKED", f"This dish contains {', '.join(hit)}."
    return None


def needs_second_confirmation(total: int, budget: int | None) -> bool:
    """Above ₹2,000, or above the profile's soft budget, the user must say yes twice."""
    return total > SECOND_CONFIRMATION_ABOVE or (budget is not None and total > budget)


def travel_minutes(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    # Haversine distance, times 1.3 for roads, at 25 km/h.
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    km = 2 * 6371 * math.asin(math.sqrt(a))
    return km * 1.3 / 25 * 60


def eta_minutes(max_prep: int, travel: float) -> int:
    """Longest prep in the cart plus travel, rounded up."""
    return math.ceil(max_prep + travel)


def order_status(
    placed_at: datetime,
    eta: int,
    now: datetime,
    speed: float,
    cancelled_at: datetime | None = None,
) -> str:
    """Status is computed from time, never stored."""
    if cancelled_at is not None:
        return "CANCELLED"
    # max(0, ...): a clock a moment behind placed_at still means PLACED.
    share = max(0.0, (now - placed_at).total_seconds() / 60 * speed / eta)
    return [name for name, start in STATUSES if share >= start][-1]


def timeline(placed_at: datetime, eta: int, speed: float) -> list[tuple[str, datetime]]:
    """When each status starts, in real time."""
    return [(name, placed_at + timedelta(minutes=eta * start / speed)) for name, start in STATUSES]
