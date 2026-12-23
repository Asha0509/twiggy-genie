"""Tables, as described in docs/SCHEMA.md. Money is whole rupees."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    # Every datetime column is timestamptz.
    type_annotation_map = {datetime: DateTime(timezone=True)}


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str | None] = mapped_column(unique=True)  # eval users have none
    password_hash: Mapped[str | None]
    name: Mapped[str]
    address: Mapped[str]
    city: Mapped[str]
    lat: Mapped[float]  # city centre, set at creation (SPEC §5)
    lng: Mapped[float]
    diet: Mapped[str]
    allergens: Mapped[list[str]] = mapped_column(ARRAY(String))
    budget: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Token(Base):
    __tablename__ = "tokens"

    # Only the hash is stored, so a leaked database cannot be used to log in.
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    # Stored only so tests can prove it never leaks: some contain prompt injections.
    description: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]


class Dish(Base):
    __tablename__ = "dishes"
    # The dataset README says 1 to 5, but the files also contain 0.
    __table_args__ = (CheckConstraint("spice_level BETWEEN 0 AND 5"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list[str]] = mapped_column(ARRAY(String))
    price: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[float]


class Cart(Base):
    __tablename__ = "carts"
    __table_args__ = (
        # One active cart per user.
        Index(
            "one_active_cart_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))
    # Raised on every change, so a confirmation ID stops working when the cart changes.
    version: Mapped[int] = mapped_column(default=0)
    is_active: Mapped[bool] = mapped_column(default=True)


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (CheckConstraint("quantity BETWEEN 1 AND 50"),)

    cart_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("carts.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]


class Preview(Base):
    __tablename__ = "previews"

    id: Mapped[str] = mapped_column(primary_key=True)  # the confirmation ID
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    cart_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("carts.id"))
    cart_version: Mapped[int]
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    total: Mapped[int]
    eta_minutes: Mapped[int]
    restrictions: Mapped[dict[str, Any]] = mapped_column(JSONB)
    is_second: Mapped[bool]
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (Index("orders_user_placed", "user_id", "placed_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    # unique: one order per preview, even if two place_order calls race.
    preview_id: Mapped[str] = mapped_column(ForeignKey("previews.id"), unique=True)
    # Frozen copy of ID, name, price and quantity, so menu changes cannot alter an order.
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    total: Mapped[int]
    eta_minutes: Mapped[int]
    address: Mapped[str]
    placed_at: Mapped[datetime] = mapped_column(server_default=func.now())
    cancelled_at: Mapped[datetime | None]


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("messages_chat", "chat_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    chat_id: Mapped[uuid.UUID]
    role: Mapped[str]
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
