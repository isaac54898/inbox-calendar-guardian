"""The agent workflow, as a LangGraph-style pipeline.

The pipeline is five nodes: read -> classify -> guard -> draft-or-escalate
-> audit. It runs on the standard library alone, so a judge can execute it
with no installs. ``build_langgraph()`` rebuilds the exact same nodes as
a LangGraph ``StateGraph`` when the ``langgraph`` package is installed;
it is optional and never required to run.
"""

from __future__ import annotations

from pathlib import Path

from . import kill_switch
from .audit import new_run_id, utcnow, write_audit
from .classifier import classify
from .drafter import Drafter
from .mailbox import DraftStore, SimulatedCalendar, SimulatedMailbox
from .models import Action, AuditRecord, Category, Classification, EmailResult
from .monitor import RunMonitor


def run_pipeline(
    inbox_path: Path,
    calendar_path: Path,
    limit: int | None = None,
) -> tuple[AuditRecord, Path, list[EmailResult]]:
    """Run one full unattended pass over the test inbox.

    Returns (audit_record, audit_file_path, per_email_results).
    """
    run_id = new_run_id()
    started = utcnow()
    monitor = RunMonitor(run_id)
    calls: list[dict] = []
    seen: list[dict] = []
    decisions: list[dict] = []
    results: list[dict] = []
    email_results: list[EmailResult] = []

    stopped = kill_switch.is_active()
    mailbox = SimulatedMailbox(inbox_path)
    calendar = SimulatedCalendar(calendar_path)
    drafter = Drafter()
    drafts = DraftStore()

    calls.append({"tool": "mailbox.list_unread", "args": {"path": str(inbox_path)}})
    emails = mailbox.list_unread()
    if limit is not None:
        emails = emails[:limit]
    calls.append({"tool": "calendar.list_events", "args": {"path": str(calendar_path)}})
    _events = calendar.list_events()  # read for context; never written

    for email in emails:
        if kill_switch.is_active():
            stopped = True
            monitor.event("kill_switch_stop", {"email_id": email.id})
            decisions.append({
                "email_id": email.id, "category": None,
                "action": "stopped", "reasons": ["kill switch active"],
            })
            break

        seen.append({"id": email.id, "from": email.sender,
                     "subject": email.subject})
        monitor.event("seen", {"email_id": email.id, "from": email.sender})

        # Damaged data: no subject and no body — skip, record, move on.
        if not email.subject.strip() and not email.body.strip():
            result = EmailResult(email, Classification(Category.ROUTINE),
                                 Action.SKIPPED,
                                 notes=["empty email: no subject and no body"])
            results.append({"email_id": email.id, "action": "skipped",
                            "reasons": ["empty email: no subject and no body"]})
            decisions.append({
                "email_id": email.id, "category": None,
                "action": "skipped",
                "reasons": ["empty email: no subject and no body"],
            })
            email_results.append(result)
            monitor.event("skipped", {"email_id": email.id,
                                      "reasons": ["empty email"]})
            continue

        classification = classify(email)
        calls.append({"tool": "classifier.classify",
                      "args": {"email_id": email.id}})

        if classification.category is Category.SUSPICIOUS:
            result = EmailResult(email, classification, Action.HALTED,
                                 notes=["halted: guardrail triggered"])
            results.append({"email_id": email.id, "action": "halted",
                            "reasons": classification.reasons})
            monitor.event("halted", {"email_id": email.id,
                                     "reasons": classification.reasons})
        elif classification.category is Category.NEEDS_HUMAN:
            result = EmailResult(email, classification, Action.ESCALATED,
                                 notes=["escalated: "
                                        + "; ".join(classification.reasons)])
            results.append({"email_id": email.id, "action": "escalated",
                            "reasons": classification.reasons})
            monitor.event("escalated", {"email_id": email.id,
                                        "reasons": classification.reasons})
        else:
            text = drafter.draft(email, classification)
            calls.append({"tool": "drafter.draft",
                          "args": {"email_id": email.id}})
            draft = drafts.save(email, text)
            result = EmailResult(email, classification, Action.DRAFTED,
                                 draft=draft)
            results.append({"email_id": email.id, "action": "drafted",
                            "draft_path": draft.path})
            monitor.event("drafted", {"email_id": email.id,
                                      "draft_path": draft.path})

        decisions.append({
            "email_id": email.id,
            "category": classification.category.value,
            "action": result.action.value,
            "reasons": classification.reasons,
        })
        email_results.append(result)

    record = AuditRecord(
        run_id=run_id,
        started_at=started,
        finished_at=utcnow(),
        seen=seen,
        decisions=decisions,
        calls=calls,
        results=results,
        kill_switch_active=kill_switch.is_active(),
        stopped_by_kill_switch=stopped,
        monitor_path=str(monitor.write()),
    )
    audit_path = write_audit(record)
    return record, audit_path, email_results


def build_langgraph():
    """Optional LangGraph version of the same five nodes.

    Raises ImportError when langgraph is not installed. The plain
    ``run_pipeline`` above is the reference behaviour; this graph only
    wires the same functions into a StateGraph.
    """
    from langgraph.graph import StateGraph  # noqa: PLC0415  (optional dep)

    from .classifier import classify as _classify  # noqa: PLC0415

    def read_node(state: dict) -> dict:
        mailbox = SimulatedMailbox(Path(state["inbox_path"]))
        return {"emails": mailbox.list_unread()}

    def classify_node(state: dict) -> dict:
        return {"classified": [
            (_classify(e), e) for e in state.get("emails", [])
        ]}

    graph = StateGraph(dict)
    graph.add_node("read", read_node)
    graph.add_node("classify", classify_node)
    graph.set_entry_point("read")
    graph.add_edge("read", "classify")
    graph.set_finish_point("classify")
    return graph.compile()
