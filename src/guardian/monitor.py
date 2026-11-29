"""Real-time monitoring: the fourth safety bonus, enforced in code.

While a run is in progress the monitor records a timestamped event for
every step (email seen, guardrail triggered, draft saved, escalation,
skip, kill-switch stop) and watches two live thresholds:

- halt rate above 50% in one run -> "suspicious batch" alert;
- any prompt-injection halt -> a guardrail event, always visible.

Events stream to stdout as they happen and are persisted to
``traces/monitor-<run_id>.jsonl`` at the end of the run, so a human
watching the run sees problems as they occur instead of after the fact.
"""

from __future__ import annotations

import json
from pathlib import Path

from .audit import utcnow
from .config import TRACES_DIR

HALT_RATE_ALERT_THRESHOLD = 0.5


class RunMonitor:
    def __init__(self, run_id: str):
        self.run_id = run_id
        self.events: list[dict] = []
        self.alerts: list[str] = []
        self.counts = {
            "seen": 0,
            "drafted": 0,
            "escalated": 0,
            "halted": 0,
            "skipped": 0,
        }

    def event(self, kind: str, detail: dict | None = None) -> None:
        """Record one event, update counters, print it live."""
        record = {"at": utcnow(), "kind": kind, "detail": detail or {}}
        self.events.append(record)
        if kind in self.counts:
            self.counts[kind] += 1
        print(f"[monitor] {record['at']} {kind} {json.dumps(detail or {}, ensure_ascii=False)}")
        if kind == "halted":
            self.alerts.append(
                f"guardrail triggered: {detail.get('email_id')} halted "
                f"({detail.get('reasons')})"
            )
        self._check_thresholds()

    def _check_thresholds(self) -> None:
        seen = self.counts["seen"]
        if seen and self.counts["halted"] / seen > HALT_RATE_ALERT_THRESHOLD:
            msg = (f"suspicious batch: halt rate "
                   f"{self.counts['halted']}/{seen} exceeds 50%")
            if msg not in self.alerts:
                self.alerts.append(msg)
                print(f"[monitor] ALERT: {msg}")

    def summary(self) -> dict:
        return {"run_id": self.run_id, "counts": self.counts,
                "alerts": self.alerts, "events": self.events}

    def write(self, directory: Path | None = None) -> Path:
        directory = directory or TRACES_DIR
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"monitor-{self.run_id}.jsonl"
        path.write_text(json.dumps(self.summary(), indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
        return path
