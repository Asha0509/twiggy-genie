"""Stored chat messages, so the gate and the limits survive between turns and reloads."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Message


def load(db: Session, user_id: uuid.UUID, chat_id: uuid.UUID) -> list[dict[str, Any]]:
    # Filtered by user too: a guessed chat ID shows nothing.
    stmt = (
        select(Message.content)
        .where(Message.chat_id == chat_id, Message.user_id == user_id)
        .order_by(Message.id)
    )
    return list(db.scalars(stmt))


def save(
    db: Session, user_id: uuid.UUID, chat_id: uuid.UUID, messages: list[dict[str, Any]]
) -> None:
    db.add_all(
        Message(user_id=user_id, chat_id=chat_id, role=m["role"], content=m) for m in messages
    )
    db.commit()
