"""Audit trail: one JSONL file per run.

Every run writes a single record answering the four questions the
hackathon judges ask: what did it see, what did it decide, what did it
call, what did it get. Records never contain secrets, credentials, or
full email bodies — only ids, subjects, categories, actions and paths.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .config import TRACES_DIR
from .models import AuditRecord


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("run-%Y%m%d-%H%M%S")


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_audit(record: AuditRecord, directory: Path | None = None) -> Path:
    # Resolved at call time so tests can point it at a temp directory.
    directory = directory or TRACES_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{record.run_id}.jsonl"
    payload = {
        "run_id": record.run_id,
        "started_at": record.started_at,
        "finished_at": record.finished_at,
        "kill_switch_active": record.kill_switch_active,
        "stopped_by_kill_switch": record.stopped_by_kill_switch,
        "monitor_path": record.monitor_path,
        "seen": record.seen,
        "decisions": record.decisions,
        "calls": record.calls,
        "results": record.results,
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return path
