"""Inputs and outputs shared by REST and MCP. Money is whole rupees."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from app import rules

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


def _city(value: str) -> str:
    city = rules.match_city(value)
    if city is None:
        raise ValueError(f"Unknown city {value!r}. Supported: {', '.join(rules.CITY_CENTRES)}")
    return city


City = Annotated[str, AfterValidator(_city)]
# Accepts common names ("peanuts", "milk") and stores the dataset's names.
Allergens = Annotated[list[str], AfterValidator(rules.normalize_allergens)]
Budget = Annotated[int, Field(ge=1, le=100_000)]
Quantity = Annotated[int, Field(ge=0, le=50, description="Final quantity; 0 removes the dish")]
MaxTotal = Annotated[int, Field(ge=1, description="Hard limit in rupees the user stated")]


# Users
class EvalTokenIn(BaseModel):
    diet: Diet
    allergens: Allergens = []
    city: City
    budget: Budget | None = None


class SignupIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=300)
    city: City
    diet: Diet
    allergens: Allergens = []
    budget: Budget | None = None


class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class ProfileIn(BaseModel):
    """Only the fields sent are changed."""

    name: str | None = Field(None, min_length=1, max_length=100)
    address: str | None = Field(None, min_length=1, max_length=300)
    city: City | None = None
    diet: Diet | None = None
    allergens: Allergens | None = None
    budget: Budget | None = None


class Profile(BaseModel):
    name: str
    email: str | None
    address: str
    city: str
    diet: str
    allergens: list[str]
    budget: int | None


class TokenOut(BaseModel):
    token: str


# Catalogue
class DishBrief(BaseModel):
    id: str
    name: str
    price: int
    veg_type: str
    spice_level: int
    allergens: list[str]


class RestaurantResult(BaseModel):
    id: str
    name: str
    cuisine: str
    rating: float
    is_open: bool
    eta_minutes: int
    dishes: list[DishBrief]
    why: str | None = None


class SearchOut(BaseModel):
    restaurants: list[RestaurantResult]
    note: str


class MenuDish(DishBrief):
    jain_friendly: bool
    prep_minutes: int
    rating: float
    allowed: bool
    blocked_reason: str | None


class MenuOut(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    eta_minutes: int
    dishes: list[MenuDish]


# Cart and orders
class Line(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int
    veg_type: str | None = None  # for the veg and non-veg marks; absent on early orders


class CartOut(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[Line]
    total: int
    eta_minutes: int | None


class PreviewOut(BaseModel):
    restaurant_name: str
    items: list[Line]
    total: int
    eta_minutes: int
    address: str
    confirmation_id: str
    expires_at: datetime
    needs_second_confirmation: bool
    next_step: str


class StatusTime(BaseModel):
    status: str
    at: datetime


class OrderOut(BaseModel):
    order_id: str
    status: str
    restaurant_name: str
    items: list[Line]
    total: int
    eta_minutes: int
    address: str
    placed_at: datetime
    timeline: list[StatusTime]


class PlaceOut(BaseModel):
    status: Literal["PLACED", "SECOND_CONFIRMATION_REQUIRED"]
    order: OrderOut | None = None
    confirmation_id: str | None = None
    expires_at: datetime | None = None
    next_step: str
