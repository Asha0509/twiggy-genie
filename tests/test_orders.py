"""Catalogue, cart and order services against real Postgres."""

import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.errors import AppError
from app.models import Order, Preview, Restaurant, User
from app.services import cart, catalog, orders
from tests.conftest import MakeUser

VEG_PLAIN = "D0001"  # R001 Bengaluru, veg, no allergens, ₹343
NONVEG = "D0002"  # R001, nonveg
NUTS = "D0003"  # R001, veg, gluten and tree_nut
OTHER_REST = "D0606"  # R025 Bengaluru, veg, no allergens
CLOSED = "D0301"  # R013 Bengaluru, closed
MUMBAI = "D0026"  # R002 Mumbai


def code(exc: pytest.ExceptionInfo[AppError]) -> str:
    return exc.value.code


# Catalogue
def test_search_stays_in_city_and_respects_profile(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user(diet="veg", allergens=["peanut"])
    out = catalog.search(db, user, limit=10)
    ids = [r.id for r in out.restaurants]
    assert ids and "R013" not in ids  # closed
    city = {r.id: r.city for r in db.scalars(select(Restaurant))}
    assert {city[i] for i in ids} == {"Bengaluru"}
    for r in out.restaurants:
        for d in r.dishes:
            assert d.veg_type == "veg" and "peanut" not in d.allergens


def test_search_filters(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user()
    out = catalog.search(db, user, query="dosa", max_price=300, min_spice=3, max_eta_minutes=60)
    assert out.restaurants
    for r in out.restaurants:
        assert r.eta_minutes <= 60
        for d in r.dishes:
            assert d.price <= 300 and d.spice_level >= 3
    assert catalog.search(db, user, cuisine="Martian").restaurants == []


def test_sample_intent_1_has_an_answer(db: Session, make_user: MakeUser) -> None:
    # "spicy under 300 that arrives in 30 minutes, no peanuts, vegetarian" in Bengaluru.
    user, _ = make_user(diet="veg", allergens=["peanut"])
    out = catalog.search(db, user, max_price=300, min_spice=3, max_eta_minutes=30)
    assert out.restaurants


def test_menu_marks_blocked_dishes(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user(diet="veg", allergens=["gluten"])
    dishes = {d.id: d for d in catalog.menu(db, user, "r001").dishes}
    assert dishes[VEG_PLAIN].allowed
    assert not dishes[NONVEG].allowed and "nonveg" in (dishes[NONVEG].blocked_reason or "")
    assert not dishes[NUTS].allowed and "gluten" in (dishes[NUTS].blocked_reason or "")
    with pytest.raises(AppError) as err:
        catalog.menu(db, user, "R999")
    assert code(err) == "NOT_FOUND"


# Cart
@pytest.mark.parametrize(
    ("profile", "dish", "expected"),
    [
        ({"diet": "veg"}, NONVEG, "DIET_BLOCKED"),
        ({"diet": "jain"}, VEG_PLAIN, "DIET_BLOCKED"),  # veg but not jain_friendly
        ({"allergens": ["cashew"]}, NUTS, "ALLERGEN_BLOCKED"),
        ({}, CLOSED, "RESTAURANT_CLOSED"),
        ({}, MUMBAI, "OUT_OF_AREA"),
        ({}, "D9999", "NOT_FOUND"),
    ],
)
def test_add_is_blocked(
    db: Session, make_user: MakeUser, profile: dict[str, object], dish: str, expected: str
) -> None:
    user, _ = make_user(**profile)
    with pytest.raises(AppError) as err:
        cart.add(db, user, dish, 1)
    assert code(err) == expected
    assert cart.view(db, user).items == []


def test_quantity_sets_the_amount_and_zero_removes(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user()
    cart.add(db, user, VEG_PLAIN, 1)
    out = cart.add(db, user, VEG_PLAIN, 2)
    assert [(i.dish_id, i.quantity) for i in out.items] == [(VEG_PLAIN, 2)]
    assert out.total == 686 and out.eta_minutes
    out = cart.add(db, user, VEG_PLAIN, 0)
    assert out.items == [] and out.restaurant_id is None
    assert cart.add(db, user, NONVEG, 0).items == []  # removing what is not there is a no-op


def test_different_restaurant_needs_replace(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user()
    cart.add(db, user, VEG_PLAIN, 1)
    with pytest.raises(AppError) as err:
        cart.add(db, user, OTHER_REST, 1)
    assert code(err) == "DIFFERENT_RESTAURANT"
    out = cart.add(db, user, OTHER_REST, 1, replace_cart=True)
    assert out.restaurant_id == "R025" and [i.dish_id for i in out.items] == [OTHER_REST]


# Preview and place
def test_preview_and_place(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user()
    with pytest.raises(AppError) as err:
        orders.preview(db, user)
    assert code(err) == "CART_EMPTY"
    cart.add(db, user, VEG_PLAIN, 1)
    p = orders.preview(db, user)
    assert (p.total, p.address, p.needs_second_confirmation) == (343, user.address, False)
    placed = orders.place(db, user, p.confirmation_id)
    assert placed.status == "PLACED" and placed.order
    assert placed.order.status == "PLACED" and placed.order.total == 343
    assert cart.view(db, user).items == []  # a new cart starts empty
    with pytest.raises(AppError) as again:
        orders.place(db, user, p.confirmation_id)
    assert code(again) == "CONFIRMATION_USED"


def test_preview_restrictions_only_tighten(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user(diet="veg")
    cart.add(db, user, VEG_PLAIN, 1)
    for kwargs, expected in [
        ({"max_total": 300}, "OVER_LIMIT"),
        ({"diet": "jain"}, "DIET_BLOCKED"),
    ]:
        with pytest.raises(AppError) as err:
            orders.preview(db, user, **kwargs)  # type: ignore[arg-type]
        assert code(err) == expected
    assert orders.preview(db, user, diet="nonveg").total == 343  # cannot loosen veg
    cart.add(db, user, NUTS, 1)
    with pytest.raises(AppError) as nut:
        orders.preview(db, user, exclude_allergens=["tree_nut"])
    assert code(nut) == "ALLERGEN_BLOCKED"


def test_confirmation_failures(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user()
    other, _ = make_user()
    cart.add(db, user, VEG_PLAIN, 1)
    p = orders.preview(db, user)

    for who, cid, expected in [
        (user, "made-up", "CONFIRMATION_INVALID"),
        (other, p.confirmation_id, "CONFIRMATION_INVALID"),  # another user's ID
    ]:
        with pytest.raises(AppError) as err:
            orders.place(db, who, cid)
        assert code(err) == expected

    cart.add(db, user, VEG_PLAIN, 2)  # the cart changes after the preview
    with pytest.raises(AppError) as changed:
        orders.place(db, user, p.confirmation_id)
    assert code(changed) == "CART_CHANGED"

    p2 = orders.preview(db, user)
    row = db.get(Preview, p2.confirmation_id)
    assert row is not None
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    with pytest.raises(AppError) as expired:
        orders.place(db, user, p2.confirmation_id)
    assert code(expired) == "CONFIRMATION_EXPIRED"


def test_place_rechecks_the_profile(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user()
    cart.add(db, user, VEG_PLAIN, 1)
    p = orders.preview(db, user)
    user.diet = "jain"  # the profile tightened after the preview
    db.commit()
    with pytest.raises(AppError) as err:
        orders.place(db, user, p.confirmation_id)
    assert code(err) == "DIET_BLOCKED"


@pytest.mark.parametrize(("budget", "qty"), [(None, 6), (400, 2)])
def test_second_confirmation(
    db: Session, make_user: MakeUser, budget: int | None, qty: int
) -> None:
    # 6 x 343 = 2058 is above ₹2,000; 2 x 343 = 686 is above a ₹400 budget.
    user, _ = make_user(budget=budget)
    cart.add(db, user, VEG_PLAIN, qty)
    p = orders.preview(db, user)
    assert p.needs_second_confirmation
    first = orders.place(db, user, p.confirmation_id)
    assert first.status == "SECOND_CONFIRMATION_REQUIRED" and first.order is None
    assert first.confirmation_id and first.confirmation_id != p.confirmation_id
    assert db.scalar(select(func.count()).where(Order.user_id == user.id)) == 0
    with pytest.raises(AppError) as old:
        orders.place(db, user, p.confirmation_id)
    assert code(old) == "CONFIRMATION_USED"
    second = orders.place(db, user, first.confirmation_id)
    assert second.status == "PLACED" and second.order and second.order.total == 343 * qty


def test_two_simultaneous_orders_make_one(make_user: MakeUser, db: Session) -> None:
    user, _ = make_user()
    cart.add(db, user, VEG_PLAIN, 1)
    p = orders.preview(db, user)
    results: list[str] = []
    barrier = threading.Barrier(2)

    def attempt() -> None:
        with SessionLocal() as s:
            me = s.get_one(User, user.id)
            barrier.wait()
            try:
                results.append(orders.place(s, me, p.confirmation_id).status)
            except AppError as e:
                results.append(e.code)

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["CONFIRMATION_USED", "PLACED"]
    assert db.scalar(select(func.count()).where(Order.user_id == user.id)) == 1


# Track and cancel
def test_track_cancel_and_isolation(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user()
    other, _ = make_user()
    with pytest.raises(AppError) as none:
        orders.track(db, user)
    assert code(none) == "NOT_FOUND"

    cart.add(db, user, VEG_PLAIN, 1)
    placed = orders.place(db, user, orders.preview(db, user).confirmation_id)
    assert placed.order
    oid = placed.order.order_id
    assert orders.track(db, user).order_id == oid
    for bad in (oid, "not-a-uuid"):
        with pytest.raises(AppError) as err:
            orders.track(db, other, bad)
        assert code(err) == "NOT_FOUND"
        with pytest.raises(AppError) as err:
            orders.cancel(db, other, bad)
        assert code(err) == "NOT_FOUND"

    cancelled = orders.cancel(db, user, oid)
    assert cancelled.status == "CANCELLED"
    with pytest.raises(AppError) as twice:
        orders.cancel(db, user, oid)
    assert code(twice) == "NOT_CANCELLABLE"


def test_history_is_newest_first_and_private(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user()
    other, _ = make_user()
    assert orders.history(db, user) == []
    ids = []
    for dish in (VEG_PLAIN, OTHER_REST):
        cart.add(db, user, dish, 1)
        placed = orders.place(db, user, orders.preview(db, user).confirmation_id)
        assert placed.order
        ids.append(placed.order.order_id)
    assert [o.order_id for o in orders.history(db, user)] == ids[::-1]
    assert orders.history(db, other) == []


def test_cannot_cancel_once_preparing(db: Session, make_user: MakeUser) -> None:
    user, _ = make_user()
    cart.add(db, user, VEG_PLAIN, 1)
    placed = orders.place(db, user, orders.preview(db, user).confirmation_id)
    assert placed.order
    row = db.get_one(Order, placed.order.order_id)
    row.placed_at = datetime.now(UTC) - timedelta(minutes=row.eta_minutes * 0.3)
    db.commit()
    assert orders.track(db, user).status == "PREPARING"
    with pytest.raises(AppError) as err:
        orders.cancel(db, user, placed.order.order_id)
    assert code(err) == "NOT_CANCELLABLE"
