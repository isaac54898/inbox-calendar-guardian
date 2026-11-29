"""Configuration: paths and environment, standard library only.

No secrets are ever read from anywhere except the local ``.env`` file,
and no secret is ever written to disk, to the audit trail, or to a draft.
``.env.example`` documents every variable; every one of them is optional
for the demo run.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
DRAFTS_DIR = DATA_DIR / "drafts"
# Official brief layout: run traces live in traces/ (real run logs).
TRACES_DIR = REPO_ROOT / "traces"
KILL_SWITCH_FILE = REPO_ROOT / ".kill-switch"

DEFAULT_INBOX = DATA_DIR / "sample_inbox.json"
DEFAULT_CALENDAR = DATA_DIR / "sample_calendar.json"


def load_dotenv(path: Path | None = None) -> dict[str, str]:
    """Minimal .env reader. Returns {} when the file does not exist."""
    env: dict[str, str] = {}
    target = path or (REPO_ROOT / ".env")
    if not target.exists():
        return env
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def get_settings() -> dict[str, str]:
    """Environment variables, with .env values as fallback (never overrides)."""
    file_env = load_dotenv()
    settings = dict(file_env)
    settings.update({k: v for k, v in os.environ.items() if v})
    return settings
