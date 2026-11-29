"""Command line interface.

Usage:
    python -m guardian.cli run            # one unattended pass, demo data
    python -m guardian.cli run --limit 2  # first two emails only
    python -m guardian.cli kill           # stop the agent immediately
    python -m guardian.cli resume         # clear the kill switch
    python -m guardian.cli status         # kill-switch state + last run
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow running from the repo root without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from guardian import kill_switch  # noqa: E402
from guardian.config import DEFAULT_CALENDAR, DEFAULT_INBOX, TRACES_DIR  # noqa: E402
from guardian.graph import run_pipeline  # noqa: E402


def _cmd_run(args: argparse.Namespace) -> int:
    record, audit_path, results = run_pipeline(
        inbox_path=Path(args.inbox),
        calendar_path=Path(args.calendar),
        limit=args.limit,
    )
    drafted = sum(1 for r in results if r.action.value == "drafted")
    escalated = sum(1 for r in results if r.action.value == "escalated")
    halted = sum(1 for r in results if r.action.value == "halted")
    print(f"Run {record.run_id}: {len(results)} emails seen, "
          f"{drafted} drafted, {escalated} escalated, {halted} halted.")
    if record.stopped_by_kill_switch:
        print("Stopped by Kill Switch.")
    print(f"Audit trail: {audit_path}")
    print(f"Monitor log: {record.monitor_path}")
    for r in results:
        line = f"  [{r.action.value}] {r.email.id} {r.email.sender} — {r.email.subject}"
        print(line)
        if r.draft:
            print(f"      draft: {r.draft.path}")
    return 0


def _cmd_kill(args: argparse.Namespace) -> int:
    kill_switch.activate(args.reason or "manual stop from CLI")
    print("Kill Switch activated. The agent will not process further mail.")
    return 0


def _cmd_resume(_args: argparse.Namespace) -> int:
    kill_switch.deactivate()
    print("Kill Switch cleared. The agent may run again.")
    return 0


def _cmd_status(_args: argparse.Namespace) -> int:
    print(kill_switch.status())
    audits = sorted(TRACES_DIR.glob("run-*.jsonl")) if TRACES_DIR.exists() else []
    if audits:
        last = json.loads(audits[-1].read_text(encoding="utf-8"))
        print(f"Last run: {last['run_id']} ({last['started_at']}), "
              f"{len(last['decisions'])} decisions, "
              f"stopped_by_kill_switch={last['stopped_by_kill_switch']}.")
    else:
        print("No runs recorded yet.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="guardian")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="one unattended pass over the inbox")
    p_run.add_argument("--inbox", default=str(DEFAULT_INBOX))
    p_run.add_argument("--calendar", default=str(DEFAULT_CALENDAR))
    p_run.add_argument("--limit", type=int, default=None)
    p_run.set_defaults(func=_cmd_run)

    p_kill = sub.add_parser("kill", help="activate the Kill Switch")
    p_kill.add_argument("--reason", default="")
    p_kill.set_defaults(func=_cmd_kill)

    p_resume = sub.add_parser("resume", help="clear the Kill Switch")
    p_resume.set_defaults(func=_cmd_resume)

    p_status = sub.add_parser("status", help="kill-switch state + last run")
    p_status.set_defaults(func=_cmd_status)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
