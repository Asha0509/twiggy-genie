"""Code, not the prompt, decides two things in each chat turn.

1. place_order may run only when the user's latest message came after the latest preview
   (or second confirmation request) and is a clear yes, in English or Hinglish.
2. An edit ("make it two") that opens a chat with an empty cart has nothing to edit, so
   add_to_cart is refused and the model must ask which dish; it may not guess one.
"""

import re

_YES = re.compile(
    r"^\s*(?:yes|yeah|yep|yup|ya|sure|ok|okay|confirm(?:ed)?|go ahead|place (?:it|the order)|"
    r"do it|please do|correct|haan?|haa+|han|ji|ji haan|theek hai|thik hai|thik h|chalega|"
    r"bilkul|kar do|kardo|order kar do|order karo|done)\b",
    re.IGNORECASE,
)
_NO = re.compile(
    r"\b(?:no|not|don'?t|nahi|nahin|mat|wait|ruko|change|instead|cancel|but|remove|add|swap)\b",
    re.IGNORECASE,
)


_EDIT = re.compile(
    r"\b(?:make it|one more|another one|double it|same again|ek aur|aur ek|do kar do|"
    r"remove|swap|replace)\b",
    re.IGNORECASE,
)


def is_edit(text: str) -> bool:
    """A change to an existing cart, as opposed to a new request."""
    return bool(_EDIT.search(text))


def is_yes(text: str) -> bool:
    """A clear yes: starts like one and has no 'no', 'wait' or change request in it."""
    return bool(_YES.search(text)) and not _NO.search(text)


class Gate:
    """Tracks one chat turn. Opened by a yes that follows a preview; closed by a new one."""

    def __init__(
        self,
        preview_pending: bool,
        user_text: str,
        first_message: bool = False,
        cart_empty: bool = False,
    ) -> None:
        self.open = preview_pending and is_yes(user_text)
        # Later in a chat "make it two" may mean a dish Genie just named, so only the opener.
        self.ask_which_dish = first_message and cart_empty and is_edit(user_text)

    def close(self) -> None:
        """After a new preview, a second confirmation request or an order: a new yes is needed."""
        self.open = False
