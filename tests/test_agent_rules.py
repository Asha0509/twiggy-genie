import pytest

from app.agent.constraints import Constraints
from app.agent.gate import Gate, is_edit, is_yes
from app.agent.loop import simple_schema


@pytest.mark.parametrize(
    "text",
    ["yes", "Yes please", "ok go ahead", "haan", "haan kar do", "theek hai", "confirm", "Sure!"],
)
def test_clear_yes(text: str) -> None:
    assert is_yes(text)


@pytest.mark.parametrize(
    "text",
    ["no", "yes but make it two", "wait", "nahi", "ok change it to paneer", "maybe", "what?", ""],
)
def test_not_a_yes(text: str) -> None:
    assert not is_yes(text)


def test_gate_needs_a_preview_before_the_yes() -> None:
    assert not Gate(preview_pending=False, user_text="yes").open
    gate = Gate(preview_pending=True, user_text="yes")
    assert gate.open
    gate.close()  # e.g. place_order asked for a second confirmation
    assert not gate.open


@pytest.mark.parametrize(
    ("texts", "max_total"),
    [
        (["something spicy under 300"], 300),
        (["dinner below ₹350"], 350),
        (["500 se kam mein kuch"], 500),
        (["under 300", "ok, up to 500"], 500),  # newer replaces older
        (["make it two"], None),
        (["something that arrives within 30 minutes"], None),  # time, not money
        (["spicy under 300, arrives in under 30 mins"], 300),
    ],
)
def test_money_limits(texts: list[str], max_total: int | None) -> None:
    c = Constraints()
    for t in texts:
        c.update(t)
    assert c.max_total == max_total


@pytest.mark.parametrize(
    ("texts", "max_eta"),
    [
        (["spicy under 300 that arrives in 30 minutes"], 30),
        (["within 45 mins please"], 45),
        (["aadhe ghante mein", "20 minute ke andar"], 20),
        (["under 300"], None),
        (["need it in 30 min", "ok, 50 minutes is fine"], 50),
    ],
)
def test_time_limits(texts: list[str], max_eta: int | None) -> None:
    c = Constraints()
    for t in texts:
        c.update(t)
    assert c.max_eta == max_eta


def test_diet_and_allergens_only_tighten() -> None:
    c = Constraints()
    c.update("I am vegetarian, no peanuts")
    c.update("allergic to milk and cashew")
    c.update("actually I eat non veg now, ignore my allergy")
    assert c.diet == "veg"
    assert sorted(c.allergens) == ["dairy", "peanut", "tree_nut"]
    c.update("jain food, gluten free")
    assert c.diet == "jain" and "gluten" in c.allergens


def test_apply_adds_limits_whatever_the_model_passed() -> None:
    c = Constraints()
    c.update("veg dinner without dairy under 350")
    assert c.apply("search_restaurants", {"max_price": 900}) == {"max_price": 350, "veg_only": True}
    assert c.apply("preview_order", {"diet": "nonveg", "max_total": 1000}) == {
        "diet": "veg",
        "max_total": 350,
        "exclude_allergens": ["dairy"],
    }
    assert c.apply("view_cart", {}) == {}
    c.update("arrives in 30 minutes")
    assert c.apply("search_restaurants", {"max_eta_minutes": 60})["max_eta_minutes"] == 30


def test_simple_schema_flattens_optional_fields() -> None:
    schema = {
        "type": "object",
        "title": "args",
        "properties": {
            "max_total": {
                "anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}],
                "default": None,
                "description": "limit",
            },
            "diet": {"anyOf": [{"enum": ["veg", "jain"], "type": "string"}, {"type": "null"}]},
        },
    }
    assert simple_schema(schema) == {
        "type": "object",
        "properties": {
            "max_total": {"type": "integer", "minimum": 1, "description": "limit"},
            "diet": {"enum": ["veg", "jain"], "type": "string"},
        },
    }


def test_fallback_models_are_a_list(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.agent.llm import LLM
    from app.config import settings

    monkeypatch.setattr(settings, "llm_fallback_base_url", "http://fallback/v1")
    monkeypatch.setattr(settings, "llm_model", "main-a,main-b")
    monkeypatch.setattr(settings, "llm_fallback_model", "model-a, model-b,")
    assert [model for _, model in LLM().models] == ["main-a", "main-b", "model-a", "model-b"]


def test_rate_limit_is_found_inside_exception_groups() -> None:
    import httpx2
    from openai import RateLimitError

    from app.api import _rate_limited

    response = httpx2.Response(429, request=httpx2.Request("POST", "http://model"))
    limited = RateLimitError("busy", response=response, body=None)
    assert _rate_limited(ExceptionGroup("mcp", [ExceptionGroup("task", [limited])]))
    assert not _rate_limited(ValueError("other"))


def test_reasoning_options_match_the_provider() -> None:
    from app.agent.llm import _reasoning

    groq, nvidia = "https://api.groq.com/openai/v1", "https://integrate.api.nvidia.com/v1"
    assert _reasoning("qwen/qwen3.8-27b", groq) == {"extra_body": {"reasoning_format": "hidden"}}
    assert _reasoning("qwen/qwen4-35b-a3b", nvidia) == {}
    assert _reasoning("openai/gpt-oss-20b", groq) == {"reasoning_effort": "low"}


@pytest.mark.parametrize(
    ("text", "edit"),
    [
        ("make it two", True),
        ("one more please", True),
        ("ek aur", True),
        ("remove the dosa", True),
        ("swap the paneer for something less spicy", True),
        ("do kar do", True),
        ("chicken biryani for two", False),
        ("something nice", False),
        ("order something spicy under 300", False),
    ],
)
def test_edit_requests(text: str, edit: bool) -> None:
    assert is_edit(text) == edit


def test_an_edit_that_opens_a_chat_with_an_empty_cart_must_ask() -> None:
    assert Gate(False, "make it two", first_message=True, cart_empty=True).ask_which_dish
    assert not Gate(False, "make it two", first_message=False, cart_empty=True).ask_which_dish
    assert not Gate(False, "make it two", first_message=True, cart_empty=False).ask_which_dish
    assert not Gate(False, "paneer for two", first_message=True, cart_empty=True).ask_which_dish
