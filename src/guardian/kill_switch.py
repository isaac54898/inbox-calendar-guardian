"""Kill Switch: one command stops the agent, one resumes it.

The switch is a single flag file at the repo root. ``run`` checks it
before every email and after every email, so the worst case is one email
processed after the switch is hit. The flag file is git-ignored and never
committed.
"""

from __future__ import annotations

from .config import KILL_SWITCH_FILE


def activate(reason: str = "") -> None:
    KILL_SWITCH_FILE.write_text(
        f"activated\nreason: {reason}\n", encoding="utf-8"
    )


def deactivate() -> None:
    if KILL_SWITCH_FILE.exists():
        KILL_SWITCH_FILE.unlink()


def is_active() -> bool:
    return KILL_SWITCH_FILE.exists()


def status() -> str:
    if not is_active():
        return "Kill Switch is OFF — the agent may run."
    detail = KILL_SWITCH_FILE.read_text(encoding="utf-8").strip()
    return f"Kill Switch is ON — the agent will not run.\n{detail}"
