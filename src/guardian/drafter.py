"""Draft generation.

v1 drafts from templates, so the demo runs with zero model cost and zero
API keys. A real model plugs in through the ``DraftModel`` protocol:
implement ``draft(email, classification)`` and pass it to ``Drafter``.
The drafter never sends anything; it only returns text that the caller
saves through ``DraftStore``.
"""

from __future__ import annotations

from typing import Protocol

from .models import Category, Classification, Email


class DraftModel(Protocol):
    def draft(self, email: Email, classification: Classification) -> str: ...


class TemplateDraftModel:
    """Template drafts. Honest, boring, and safe for a v1 skeleton."""

    def draft(self, email: Email, classification: Classification) -> str:
        greeting = f"Hi {email.sender.split('@')[0]},"
        if classification.category is Category.URGENT:
            body = (
                "Thanks for flagging this — I have seen it and will come back "
                "to you shortly with a full reply."
            )
        elif classification.category is Category.ROUTINE:
            body = (
                "Thanks for your message. I have noted it and will reply "
                "with more detail soon."
            )
        else:
            body = "Thanks for your message."
        return (
            f"{greeting}\n\n{body}\n\n"
            f"(Draft only — written by the guardian agent, awaiting human "
            f"approval before anything is sent.)"
        )


class Drafter:
    def __init__(self, model: DraftModel | None = None):
        self.model = model or TemplateDraftModel()

    def draft(self, email: Email, classification: Classification) -> str:
        return self.model.draft(email, classification)
