"""Limits the user states in words, kept for the whole chat and added to every tool call.

The model may forget "under 300" three turns later; this code does not. Diet and allergens
only tighten. A newer money limit replaces an older one ("ok, up to 500").
"""

import re
from dataclasses import dataclass, field
from typing import Any

from app.rules import ALLERGEN_ALIASES, ALLERGENS, stricter_diet  # pure tables and rules

# English and Hinglish ways to state a money limit. "within 30 minutes" is time, not money.
_LIMIT = re.compile(
    r"(?:under|below|within|less than|max(?:imum)?|up ?to|budget(?: of| is)?|not more than|"
    r"tak|se kam|ke andar|andar)\s*(?:rs\.?|₹|inr)?\s*(\d{2,6})(?!\d|\s*(?:min|hour|hr|km))"
    r"|(?:rs\.?|₹)?\s*(\d{2,6})\s*(?:rs|rupees?)?\s*(?:se kam|ke andar|tak|or less|max)",
    re.IGNORECASE,
)
# A delivery-time limit: "in 30 minutes", "within 45 mins", "20 minute ke andar", "aadhe ghante".
_TIME = re.compile(
    r"(\d{1,3})\s*(?:min|mins|minute|minutes)\b|(half an hour|aadh[ae] ghant[ae])", re.I
)
_DIETS = [  # strictest first; the first match wins
    ("jain", re.compile(r"\bjain\b", re.I)),
    ("veg", re.compile(r"\b(?:i am |i'm )?(?:pure )?(?:veg|vegetarian|shakahari)\b", re.I)),
    ("eggetarian", re.compile(r"\beggetarian\b", re.I)),
]
_NOT_VEG = re.compile(r"\bnon[- ]?veg", re.I)
_ALLERGY = re.compile(
    r"(?:no|without|allergic to|allergy to|avoid|free of|bina|nahi khata|nahi khati)\s+"
    # The rest of the clause; only words that name a known allergen are kept.
    r"([a-z ]+)",
    re.IGNORECASE,
)
_FREE = re.compile(r"\b([a-z]+)[- ]free\b", re.I)


@dataclass
class Constraints:
    max_total: int | None = None
    max_eta: int | None = None
    diet: str | None = None
    allergens: list[str] = field(default_factory=list)

    def update(self, text: str) -> None:
        """Read limits from one user message. Unknown words are ignored, never guessed."""
        found = [int(a or b) for a, b in _LIMIT.findall(text)]
        if found:
            self.max_total = found[-1]
        times = [int(n) if n else 30 for n, _half in _TIME.findall(text)]
        if times:
            self.max_eta = times[-1]  # a newer time replaces an older one, like money
        if not _NOT_VEG.search(text):
            for diet, pattern in _DIETS:
                if pattern.search(text):
                    self.diet = stricter_diet(diet, self.diet)
                    break
        lowered = text.lower()
        words = [m.strip() for m in _ALLERGY.findall(lowered)] + _FREE.findall(lowered)
        for phrase in words:
            for name in _allergen_names(phrase):
                if name not in self.allergens:
                    self.allergens.append(name)

    def apply(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """Add the stated limits to a tool call, whatever the model passed."""
        args = dict(args)
        if tool == "search_restaurants":
            if self.max_total is not None:
                current = args.get("max_price")
                args["max_price"] = min(current, self.max_total) if current else self.max_total
            if self.max_eta is not None:
                current = args.get("max_eta_minutes")
                args["max_eta_minutes"] = min(current, self.max_eta) if current else self.max_eta
            if self.diet in ("veg", "jain"):
                args["veg_only"] = True
        if tool == "preview_order":
            if self.max_total is not None:
                current = args.get("max_total")
                args["max_total"] = min(current, self.max_total) if current else self.max_total
            if self.diet:
                args["diet"] = stricter_diet(self.diet, args.get("diet"))
            if self.allergens:
                args["exclude_allergens"] = sorted(
                    set(args.get("exclude_allergens") or []) | set(self.allergens)
                )
        return args

    def describe(self) -> str:
        parts = []
        if self.max_total is not None:
            parts.append(f"total at most ₹{self.max_total}")
        if self.max_eta is not None:
            parts.append(f"arrives within {self.max_eta} min")
        if self.diet:
            parts.append(f"diet {self.diet}")
        if self.allergens:
            parts.append("no " + ", ".join(self.allergens))
        return "; ".join(parts) or "none"


def _allergen_names(phrase: str) -> list[str]:
    """Map words in a phrase to the dataset's allergen names, through the shared alias table."""
    out = []
    for word in [phrase, *phrase.split()]:
        key = ALLERGEN_ALIASES.get(word, word.replace(" ", "_"))
        if key in ALLERGENS and key not in out:
            out.append(key)
    return out
