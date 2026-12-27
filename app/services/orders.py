"""Preview, place, track and cancel. No order is created without a valid confirmation ID."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules, schemas
from app.config import settings
from app.errors import AppError
from app.models import Cart, Order, Preview, Restaurant, User
from app.services import cart as carts
from app.services.catalog import block_for

CONFIRMATION_MINUTES = 10
ASK_AGAIN = (
    "Show the user the dishes, total, ETA and address, and wait for a clear yes. "
    "Then call place_order with this confirmation_id."
)


def _check_cart(
    db: Session, user: User, cart: Cart, restrictions: dict[str, object]
) -> tuple[schemas.CartOut, int]:
    """Re-run every guardrail on the cart as it is now. Returns the cart and its ETA."""
    rows = carts.lines(db, cart)
    if not rows:
        raise AppError("CART_EMPTY", "The cart is empty.", "Add dishes with add_to_cart.")
    rest = db.get_one(Restaurant, cart.restaurant_id)
    diet = restrictions.get("diet")
    allergens = restrictions.get("allergens")
    for _, dish in rows:
        block = block_for(
            user,
            dish,
            rest,
            diet if isinstance(diet, str) else None,
            allergens if isinstance(allergens, list) else None,
        )
        if block:
            raise AppError(
                block[0],
                f"{dish.name}: {block[1]}",
                "Remove it with add_to_cart quantity 0, or choose another dish.",
            )
    out = carts.to_out(db, user, cart)
    max_total = restrictions.get("max_total")
    if isinstance(max_total, int) and out.total > max_total:
        raise AppError(
            "OVER_LIMIT",
            f"The total ₹{out.total} is above the limit of ₹{max_total}.",
            "Lower the quantity or choose cheaper dishes.",
        )
    return out, out.eta_minutes or 0  # set for every non-empty cart


def _new_preview(
    db: Session,
    user: User,
    cart: Cart,
    out: schemas.CartOut,
    eta: int,
    restrictions: dict[str, object],
    is_second: bool,
) -> Preview:
    preview = Preview(
        id=secrets.token_urlsafe(16),
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        items=[line.model_dump() for line in out.items],
        total=out.total,
        eta_minutes=eta,
        restrictions=restrictions,
        is_second=is_second,
        expires_at=datetime.now(UTC) + timedelta(minutes=CONFIRMATION_MINUTES),
    )
    db.add(preview)
    return preview


def preview(
    db: Session,
    user: User,
    max_total: int | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
) -> schemas.PreviewOut:
    restrictions: dict[str, object] = {
        "diet": diet,
        "allergens": exclude_allergens or [],
        "max_total": max_total,
    }
    cart = carts.active_cart(db, user)
    try:
        out, eta = _check_cart(db, user, cart, restrictions)
    except AppError:
        db.rollback()
        raise
    p = _new_preview(db, user, cart, out, eta, restrictions, is_second=False)
    db.commit()
    second = rules.needs_second_confirmation(out.total, user.budget)
    return schemas.PreviewOut(
        restaurant_name=out.restaurant_name or "",
        items=out.items,
        total=out.total,
        eta_minutes=eta,
        address=user.address,
        confirmation_id=p.id,
        expires_at=p.expires_at,
        needs_second_confirmation=second,
        next_step=ASK_AGAIN
        + (
            " This total needs a second confirmation, which place_order will request."
            if second
            else ""
        ),
    )


def place(db: Session, user: User, confirmation_id: str) -> schemas.PlaceOut:
    try:
        return _place(db, user, confirmation_id)
    except AppError:
        db.rollback()
        raise


def _place(db: Session, user: User, confirmation_id: str) -> schemas.PlaceOut:
    # Locking the preview, then the cart, makes two simultaneous calls run one after the other.
    p = db.scalar(
        select(Preview)
        .where(Preview.id == confirmation_id, Preview.user_id == user.id)
        .with_for_update()
    )
    if p is None:
        raise AppError(
            "CONFIRMATION_INVALID", "This confirmation ID is not valid.", "Call preview_order."
        )
    if p.used_at is not None:
        raise AppError(
            "CONFIRMATION_USED", "This confirmation ID was already used.", "Call preview_order."
        )
    if p.expires_at <= datetime.now(UTC):
        raise AppError(
            "CONFIRMATION_EXPIRED", "This confirmation ID expired.", "Call preview_order again."
        )
    cart = db.scalars(select(Cart).where(Cart.id == p.cart_id).with_for_update()).one()
    if not cart.is_active or cart.version != p.cart_version:
        raise AppError(
            "CART_CHANGED", "The cart changed after the preview.", "Call preview_order again."
        )
    # The profile or the restaurant may have changed since the preview.
    out, eta = _check_cart(db, user, cart, p.restrictions)

    p.used_at = datetime.now(UTC)
    if not p.is_second and rules.needs_second_confirmation(out.total, user.budget):
        second = _new_preview(db, user, cart, out, eta, p.restrictions, is_second=True)
        db.commit()
        reason = (
            "above ₹2,000" if out.total > rules.SECOND_CONFIRMATION_ABOVE else "above your budget"
        )
        return schemas.PlaceOut(
            status="SECOND_CONFIRMATION_REQUIRED",
            confirmation_id=second.id,
            expires_at=second.expires_at,
            next_step=f"The total ₹{out.total} is {reason}. Ask the user to confirm again, "
            "then call place_order with this new confirmation_id. No order was placed yet.",
        )

    order = Order(
        user_id=user.id,
        restaurant_id=cart.restaurant_id,
        preview_id=p.id,
        items=p.items,
        total=out.total,
        eta_minutes=eta,
        address=user.address,
        placed_at=datetime.now(UTC),
    )
    db.add(order)
    cart.is_active = False
    db.commit()
    return schemas.PlaceOut(
        status="PLACED", order=_order_out(db, order), next_step="Use track_order to follow it."
    )


def _status(order: Order, now: datetime) -> str:
    return rules.order_status(
        order.placed_at, order.eta_minutes, now, settings.order_speed, order.cancelled_at
    )


def _order_out(db: Session, order: Order) -> schemas.OrderOut:
    now = datetime.now(UTC)
    status = _status(order, now)
    times = rules.timeline(order.placed_at, order.eta_minutes, settings.order_speed)
    return schemas.OrderOut(
        order_id=str(order.id),
        status=status,
        restaurant_name=db.get_one(Restaurant, order.restaurant_id).name,
        items=[schemas.Line(**line) for line in order.items],
        total=order.total,
        eta_minutes=order.eta_minutes,
        address=order.address,
        placed_at=order.placed_at,
        # Only the statuses reached so far (or before cancelling), never future ones.
        timeline=[
            schemas.StatusTime(status=name, at=at)
            for name, at in times
            if at <= (order.cancelled_at or now)
        ],
    )


def _find(db: Session, user: User, order_id: str | None, lock: bool = False) -> Order:
    stmt = select(Order).where(Order.user_id == user.id)
    if order_id:
        try:
            stmt = stmt.where(Order.id == uuid.UUID(order_id))
        except ValueError:
            raise AppError(
                "NOT_FOUND", "No order with this ID.", "Call track_order with no ID."
            ) from None
    stmt = stmt.order_by(Order.placed_at.desc()).limit(1)
    order = db.scalar(stmt.with_for_update() if lock else stmt)
    if order is None:
        raise AppError("NOT_FOUND", "No order found.", "Place an order first.")
    return order


def track(db: Session, user: User, order_id: str | None = None) -> schemas.OrderOut:
    return _order_out(db, _find(db, user, order_id))


def history(db: Session, user: User, limit: int = 20) -> list[schemas.OrderOut]:
    stmt = (
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.placed_at.desc())
        .limit(limit)
    )
    return [_order_out(db, order) for order in db.scalars(stmt)]


def cancel(db: Session, user: User, order_id: str) -> schemas.OrderOut:
    order = _find(db, user, order_id, lock=True)
    status = _status(order, datetime.now(UTC))
    if status not in rules.CANCELLABLE:
        db.rollback()
        raise AppError(
            "NOT_CANCELLABLE",
            f"The order is {status}; it can be cancelled only before PREPARING.",
            "Tell the user it cannot be cancelled now.",
        )
    order.cancelled_at = datetime.now(UTC)
    db.commit()
    return _order_out(db, order)
