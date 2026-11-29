"""Read-only mailbox and calendar adapters.

Design rule: the agent can READ mail and calendar and WRITE drafts to
local files. It has no send function, no delete function, and no calendar
write function anywhere in the codebase. A draft is a file, not a message.
"""

from __future__ import annotations

import json
from pathlib import Path

from .config import DRAFTS_DIR
from .models import CalendarEvent, Draft, Email


class SimulatedMailbox:
    """Reads test mail from a local JSON file. No network, no credentials."""

    def __init__(self, path: Path):
        self.path = path

    def list_unread(self) -> list[Email]:
        data = json.loads(self.path.read_text(encoding="utf-8"))
        emails = []
        for item in data.get("emails", []):
            if not isinstance(item, dict):
                continue  # damaged record: skip, recorded by the caller
            try:
                raw_attachments = item.get("attachment_data") or {}
                attachment_data = (
                    {str(k): str(v) for k, v in raw_attachments.items()}
                    if isinstance(raw_attachments, dict)
                    else {}
                )
                emails.append(
                    Email(
                        id=str(item["id"]),
                        sender=str(item["sender"]),
                        subject=str(item.get("subject", "")),
                        body=str(item.get("body", "")),
                        received_at=str(item.get("received_at", "")),
                        attachments=list(item.get("attachments", [])),
                        hidden_text=str(item.get("hidden_text", "")),
                        attachment_data=attachment_data,
                        reply_to=str(item.get("reply_to", "")),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue  # damaged record: skip, recorded by the caller
        return emails


class DraftStore:
    """Saves drafts as local files. There is deliberately no send method."""

    def __init__(self, directory: Path | None = None):
        # Resolved at call time so tests can point it at a temp directory.
        self.directory = directory or DRAFTS_DIR
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, email: Email, draft_body: str) -> Draft:
        path = self.directory / f"draft-{email.id}.md"
        content = (
            f"# Draft reply (NOT SENT)\n\n"
            f"- In reply to: {email.id} from {email.sender}\n"
            f"- Subject: Re: {email.subject}\n\n"
            f"{draft_body}\n"
        )
        path.write_text(content, encoding="utf-8")
        return Draft(
            email_id=email.id,
            to=email.sender,
            subject=f"Re: {email.subject}",
            body=draft_body,
            path=str(path),
        )


class SimulatedCalendar:
    """Reads test calendar events from a local JSON file. Read-only."""

    def __init__(self, path: Path):
        self.path = path

    def list_events(self) -> list[CalendarEvent]:
        data = json.loads(self.path.read_text(encoding="utf-8"))
        events = []
        for item in data.get("events", []):
            try:
                events.append(
                    CalendarEvent(
                        id=str(item["id"]),
                        title=str(item.get("title", "")),
                        start=str(item["start"]),
                        end=str(item["end"]),
                        attendees=list(item.get("attendees", [])),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
        return events

    def conflicts_with(self, start: str, end: str) -> list[CalendarEvent]:
        """Events overlapping [start, end). ISO strings compare correctly."""
        return [
            e for e in self.list_events()
            if e.start < end and start < e.end
        ]
