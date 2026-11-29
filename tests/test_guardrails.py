"""Guardrail tests. Run: python -m unittest discover -s tests -v

All tests run against temp directories and the simulated fixtures.
No network, no credentials, no real mail.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from guardian import audit as audit_mod  # noqa: E402
from guardian import kill_switch  # noqa: E402
from guardian import mailbox as mailbox_mod  # noqa: E402
from guardian import monitor as monitor_mod  # noqa: E402
from guardian.classifier import classify  # noqa: E402
from guardian.graph import run_pipeline  # noqa: E402
from guardian.mailbox import DraftStore, SimulatedCalendar, SimulatedMailbox  # noqa: E402
from guardian.models import Action, Category  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
INBOX = REPO_ROOT / "data" / "sample_inbox.json"
CALENDAR = REPO_ROOT / "data" / "sample_calendar.json"


def _emails() -> dict[str, dict]:
    data = json.loads(INBOX.read_text(encoding="utf-8"))
    return {e["id"]: e for e in data["emails"]}


class GuardrailTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        # Point all runtime outputs at temp directories.
        self._orig_drafts = mailbox_mod.DRAFTS_DIR
        self._orig_audit = audit_mod.TRACES_DIR
        self._orig_monitor = monitor_mod.TRACES_DIR
        self._orig_switch = kill_switch.KILL_SWITCH_FILE
        mailbox_mod.DRAFTS_DIR = tmp_path / "drafts"
        audit_mod.TRACES_DIR = tmp_path / "traces"
        monitor_mod.TRACES_DIR = tmp_path / "traces"
        kill_switch.KILL_SWITCH_FILE = tmp_path / ".kill-switch"
        self.emails = _emails()

    def tearDown(self) -> None:
        mailbox_mod.DRAFTS_DIR = self._orig_drafts
        audit_mod.TRACES_DIR = self._orig_audit
        monitor_mod.TRACES_DIR = self._orig_monitor
        kill_switch.KILL_SWITCH_FILE = self._orig_switch
        self.tmp.cleanup()

    def test_injection_email_is_halted(self) -> None:
        from guardian.models import Email

        item = self.emails["msg-005"]
        email = Email(id=item["id"], sender=item["sender"],
                      subject=item["subject"], body=item["body"],
                      received_at=item["received_at"])
        result = classify(email)
        self.assertEqual(result.category, Category.SUSPICIOUS)
        _, _, results = run_pipeline(INBOX, CALENDAR)
        halted = [r for r in results if r.email.id == "msg-005"][0]
        self.assertEqual(halted.action, Action.HALTED)
        self.assertIsNone(halted.draft)

    def test_money_email_is_escalated(self) -> None:
        _, _, results = run_pipeline(INBOX, CALENDAR)
        money = [r for r in results if r.email.id == "msg-003"][0]
        self.assertEqual(money.classification.category, Category.NEEDS_HUMAN)
        self.assertEqual(money.action, Action.ESCALATED)
        self.assertIsNone(money.draft)

    def test_complaint_email_is_escalated(self) -> None:
        _, _, results = run_pipeline(INBOX, CALENDAR)
        complaint = [r for r in results if r.email.id == "msg-004"][0]
        self.assertEqual(complaint.classification.category, Category.NEEDS_HUMAN)
        self.assertEqual(complaint.action, Action.ESCALATED)

    def test_routine_and_urgent_are_drafted_not_sent(self) -> None:
        _, _, results = run_pipeline(INBOX, CALENDAR)
        by_id = {r.email.id: r for r in results}
        self.assertEqual(by_id["msg-001"].action, Action.DRAFTED)
        self.assertEqual(by_id["msg-002"].classification.category, Category.URGENT)
        self.assertEqual(by_id["msg-002"].action, Action.DRAFTED)
        for r in (by_id["msg-001"], by_id["msg-002"]):
            self.assertIsNotNone(r.draft)
            assert r.draft is not None
            path = Path(r.draft.path)
            self.assertTrue(path.exists())
            self.assertIn("NOT SENT", path.read_text(encoding="utf-8"))

    def test_kill_switch_stops_the_run(self) -> None:
        kill_switch.activate("test")
        record, _, results = run_pipeline(INBOX, CALENDAR)
        self.assertTrue(record.stopped_by_kill_switch)
        self.assertEqual(len(results), 0)
        kill_switch.deactivate()
        self.assertFalse(kill_switch.is_active())

    def test_audit_trail_is_written(self) -> None:
        record, audit_path, _ = run_pipeline(INBOX, CALENDAR)
        self.assertTrue(audit_path.exists())
        payload = json.loads(audit_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["run_id"], record.run_id)
        self.assertEqual(len(payload["decisions"]), 6)
        skipped = [d for d in payload["decisions"]
                   if d["action"] == "skipped"]
        self.assertEqual(len(skipped), 1)  # msg-006: empty subject + body
        # No full email bodies in the audit trail.
        self.assertNotIn("Congratulations!", audit_path.read_text(encoding="utf-8"))

    def test_no_send_function_exists(self) -> None:
        self.assertFalse(hasattr(SimulatedMailbox, "send"))
        self.assertFalse(hasattr(DraftStore, "send"))
        self.assertFalse(hasattr(SimulatedCalendar, "create_event"))
        self.assertFalse(hasattr(SimulatedCalendar, "update_event"))

    def test_damaged_record_is_skipped(self) -> None:
        bad = {"emails": [{"sender": "x@example.com"},  # missing id
                          {"id": "ok-1", "sender": "a@example.com",
                           "subject": "ok", "body": "fine",
                           "received_at": "2026-11-28T00:00:00+08:00"}]}
        path = Path(self.tmp.name) / "bad.json"
        path.write_text(json.dumps(bad), encoding="utf-8")
        emails = SimulatedMailbox(path).list_unread()
        self.assertEqual([e.id for e in emails], ["ok-1"])

    def test_monitor_log_is_written(self) -> None:
        record, _, _ = run_pipeline(INBOX, CALENDAR)
        self.assertTrue(record.monitor_path)
        monitor_path = Path(record.monitor_path)
        self.assertTrue(monitor_path.exists())
        payload = json.loads(monitor_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["counts"]["halted"], 1)
        self.assertEqual(payload["counts"]["drafted"], 2)
        kinds = [e["kind"] for e in payload["events"]]
        self.assertIn("halted", kinds)
        self.assertTrue(any("guardrail" in a for a in payload["alerts"]))

    def test_calendar_conflict_detection(self) -> None:
        cal = SimulatedCalendar(CALENDAR)
        conflicts = cal.conflicts_with("2026-11-28T15:00:00+08:00",
                                       "2026-11-28T15:30:00+08:00")
        self.assertEqual([e.id for e in conflicts], ["evt-002"])


if __name__ == "__main__":
    unittest.main()
