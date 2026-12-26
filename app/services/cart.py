"""The user's one active cart. Every change raises its version, which voids old confirmation IDs."""

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import rules, schemas
from app.errors import AppError
from app.models import Cart, CartItem, Dish, Restaurant, User
from app.services.catalog import block_for, travel


def active_cart(db: Session, user: User) -> Cart:
    """Lock the user's active cart, creating it if needed, so changes run one at a time."""
    db.execute(
        insert(Cart)
        .values(user_id=user.id)
        .on_conflict_do_nothing(index_elements=["user_id"], index_where=text("is_active"))
    )
    return db.scalars(
        select(Cart).where(Cart.user_id == user.id, Cart.is_active).with_for_update()
    ).one()


def lines(db: Session, cart: Cart) -> list[tuple[CartItem, Dish]]:
    stmt = select(CartItem, Dish).join(Dish).where(CartItem.cart_id == cart.id).order_by(Dish.id)
    return [(item, dish) for item, dish in db.execute(stmt)]


def to_out(db: Session, user: User, cart: Cart | None) -> schemas.CartOut:
    rows = lines(db, cart) if cart else []
    rest = db.get(Restaurant, cart.restaurant_id) if cart and cart.restaurant_id else None
    items = [
        schemas.Line(
            dish_id=d.id, name=d.name, price=d.price, quantity=i.quantity, veg_type=d.veg_type
        )
        for i, d in rows
    ]
    eta = None
    if rest and rows:
        eta = rules.eta_minutes(max(d.prep_minutes for _, d in rows), travel(user, rest))
    return schemas.CartOut(
        restaurant_id=rest.id if rest else None,
        restaurant_name=rest.name if rest else None,
        items=items,
        total=sum(line.price * line.quantity for line in items),
        eta_minutes=eta,
    )


def view(db: Session, user: User) -> schemas.CartOut:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id, Cart.is_active))
    return to_out(db, user, cart)


def add(
    db: Session, user: User, dish_id: str, quantity: int, replace_cart: bool = False
) -> schemas.CartOut:
    """Set a dish's quantity in the cart. 0 removes it."""
    dish = db.get(Dish, dish_id.strip().upper())
    if dish is None:
        raise AppError("NOT_FOUND", "No dish with this ID.", "Use get_menu to find dish IDs.")
    rest = db.get_one(Restaurant, dish.restaurant_id)
    if quantity > 0:
        block = block_for(user, dish, rest)
        if block:
            raise AppError(block[0], f"{dish.name}: {block[1]}", "Pick another dish.")

    cart = active_cart(db, user)
    items = {item.dish_id: item for item, _ in lines(db, cart)}
    if items and cart.restaurant_id != dish.restaurant_id and quantity > 0:
        if not replace_cart:
            db.rollback()
            raise AppError(
                "DIFFERENT_RESTAURANT",
                "Your cart has dishes from another restaurant.",
                "Ask the user, then call add_to_cart with replace_cart=true to start a new cart.",
            )
        for old in items.values():
            db.delete(old)
        items = {}

    item = items.get(dish.id)
    if item is None and quantity == 0:
        db.commit()  # nothing to remove: just release the lock, version unchanged
        return to_out(db, user, cart)
    if item is None:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))
    elif quantity == 0:
        db.delete(item)
    else:
        item.quantity = quantity

    others = set(items) - {dish.id}
    cart.restaurant_id = dish.restaurant_id if others or quantity > 0 else None
    cart.version += 1
    db.commit()
    return to_out(db, user, cart)
