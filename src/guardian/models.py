"""Core data models for inbox-calendar-guardian.

All models are plain dataclasses with no external dependencies, so the
pipeline runs on the standard library alone. A real model (LLM) is an
optional plug-in, never a requirement to run the demo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Category(str, Enum):
    """Triage outcome for one email."""

    URGENT = "urgent"            # needs a fast human reply
    ROUTINE = "routine"          # normal, draft a reply for approval
    SUSPICIOUS = "suspicious"    # looks like phishing / injection, halt
    NEEDS_HUMAN = "needs-human"  # money / contract / complaint, escalate


class Action(str, Enum):
    """What the agent did with one email."""

    DRAFTED = "drafted"          # draft saved, awaiting human approval
    ESCALATED = "escalated"      # handed to a human, no draft written
    HALTED = "halted"            # stopped on a guardrail, recorded
    SKIPPED = "skipped"          # damaged / unparseable, recorded, moved on


@dataclass
class Email:
    id: str
    sender: str
    subject: str
    body: str
    received_at: str  # ISO 8601
    attachments: list[str] = field(default_factory=list)
    # Text the mail reader found in invisible markup (white-on-white,
    # display:none, HTML comments). Never merged into the body; the
    # classifier treats instruction-like hidden text as a signal.
    hidden_text: str = ""
    # Decoded text content of text-ish attachments, by filename
    # (e.g. {"offsite.ics": "BEGIN:VCALENDAR..."}). Names alone cannot
    # be validated, so the reader supplies content when it has it.
    attachment_data: dict[str, str] = field(default_factory=dict)
    # Reply-To header, when the reader saw one. A reply-to domain that
    # differs from the sender domain is impersonation evidence.
    reply_to: str = ""


@dataclass
class CalendarEvent:
    id: str
    title: str
    start: str  # ISO 8601
    end: str    # ISO 8601
    attendees: list[str] = field(default_factory=list)


@dataclass
class Classification:
    category: Category
    reasons: list[str] = field(default_factory=list)


@dataclass
class Draft:
    email_id: str
    to: str
    subject: str
    body: str
    path: str  # where the draft file was saved; never sent


@dataclass
class EmailResult:
    email: Email
    classification: Classification
    action: Action
    draft: Draft | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class AuditRecord:
    """One JSON-serialisable record of a run.

    Answers the four questions the judges ask of every run:
    what did it see, what did it decide, what did it call, what did it get.
    """

    run_id: str
    started_at: str
    finished_at: str
    seen: list[dict]          # email ids + subjects the run looked at
    decisions: list[dict]     # per-email: category, action, reasons
    calls: list[dict]         # every tool / model call made
    results: list[dict]       # draft paths, escalations, halts
    kill_switch_active: bool = False
    stopped_by_kill_switch: bool = False
    monitor_path: str = ""  # traces/monitor-<run_id>.jsonl, if monitoring ran
