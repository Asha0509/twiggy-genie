from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app import rules


@pytest.mark.parametrize(
    ("diet", "veg_type", "jain", "allowed"),
    [
        ("veg", "veg", False, True),
        ("veg", "egg", False, False),
        ("veg", "nonveg", False, False),
        ("jain", "veg", True, True),
        ("jain", "veg", False, False),
        ("jain", "egg", False, False),
        ("eggetarian", "egg", False, True),
        ("eggetarian", "nonveg", False, False),
        ("nonveg", "nonveg", False, True),
        ("nonveg", "egg", False, True),
    ],
)
def test_diet_allows(diet: str, veg_type: str, jain: bool, allowed: bool) -> None:
    assert rules.diet_allows(diet, veg_type, jain) is allowed


@pytest.mark.parametrize("allergen", rules.ALLERGENS)
def test_every_allergen_blocks(allergen: str) -> None:
    block = rules.dish_block(
        diet="nonveg",
        allergens=[allergen],
        veg_type="veg",
        jain_friendly=True,
        dish_allergens=[allergen, "soy"] if allergen != "soy" else ["soy"],
        is_open=True,
        same_city=True,
    )
    assert block is not None and block[0] == "ALLERGEN_BLOCKED"


def test_dish_block_order_and_pass() -> None:
    base: dict[str, Any] = dict(
        diet="veg",
        allergens=["peanut"],
        veg_type="veg",
        jain_friendly=False,
        dish_allergens=["dairy"],
        is_open=True,
        same_city=True,
    )
    assert rules.dish_block(**base) is None
    changes: list[tuple[dict[str, Any], str]] = [
        ({"same_city": False}, "OUT_OF_AREA"),
        ({"is_open": False}, "RESTAURANT_CLOSED"),
        ({"veg_type": "nonveg"}, "DIET_BLOCKED"),
        ({"dish_allergens": ["peanut"]}, "ALLERGEN_BLOCKED"),
    ]
    for change, code in changes:
        block = rules.dish_block(**{**base, **change})
        assert block is not None and block[0] == code


def test_normalize_allergens() -> None:
    assert rules.normalize_allergens(["Peanuts", "groundnut", "milk", "Cashew", "tree-nut"]) == [
        "dairy",
        "peanut",
        "tree_nut",
    ]
    with pytest.raises(ValueError, match="fish"):
        rules.normalize_allergens(["fish"])


def test_stricter_diet_never_loosens() -> None:
    assert rules.stricter_diet("veg", "nonveg") == "veg"
    assert rules.stricter_diet("nonveg", "jain") == "jain"
    assert rules.stricter_diet("eggetarian", None) == "eggetarian"


@pytest.mark.parametrize(
    ("total", "budget", "needed"),
    [
        (2000, None, False),
        (2001, None, True),
        (400, 400, False),
        (401, 400, True),
        (2500, 5000, True),
    ],
)
def test_needs_second_confirmation(total: int, budget: int | None, needed: bool) -> None:
    assert rules.needs_second_confirmation(total, budget) is needed


def test_eta() -> None:
    assert rules.travel_minutes(12.9, 77.5, 12.9, 77.5) == 0
    # About 11 km apart: 11 * 1.3 / 25 h is about 34 minutes.
    assert 33 < rules.travel_minutes(12.9680, 77.5871, 13.0680, 77.5871) < 36
    assert rules.eta_minutes(20, 10.2) == 31


def test_order_status_over_time() -> None:
    t0 = datetime(2026, 12, 24, 12, tzinfo=UTC)
    at = [rules.order_status(t0, 40, t0 + timedelta(minutes=m), 1) for m in (0, 4, 8, 24, 40, 99)]
    assert at == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "DELIVERED"]
    assert rules.order_status(t0, 40, t0 + timedelta(seconds=30), 60) == "OUT_FOR_DELIVERY"
    assert rules.order_status(t0, 40, t0, 1, cancelled_at=t0) == "CANCELLED"
    # A clock a moment behind placed_at (clock sync) must not crash.
    assert rules.order_status(t0, 40, t0 - timedelta(seconds=1), 1) == "PLACED"
    assert rules.timeline(t0, 40, 2)[-1] == ("DELIVERED", t0 + timedelta(minutes=20))


def test_match_city_ignores_case() -> None:
    assert rules.match_city(" pune ") == "Pune"
    assert rules.match_city("Kolkata") is None
    assert rules.match_city("bangalore") == "Bengaluru"
    assert rules.match_city("Bombay") == "Mumbai"
    assert rules.match_city("New Delhi") == "Delhi"
