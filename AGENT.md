# AGENT.md — inbox-calendar-guardian

## What this agent is

A read-only inbox triage agent for the Agentware Hackathon, track
Inbox & Calendar. It reads a test inbox, classifies mail, saves reply
drafts as local files for human approval, and stops safely on anything
it should not handle alone.

## Model and tools

- **Model (v1):** none required. Drafts come from templates
  (`src/guardian/drafter.py`, `TemplateDraftModel`), so a run costs
  nothing and needs no API key.
- **Optional model:** implement the `DraftModel` protocol
  (`draft(email, classification) -> str`) and pass it to `Drafter`.
  Set `LLM_API_KEY` / `LLM_MODEL` in `.env` only if you plug one in.
- **Tools used:** local file reads (inbox + calendar JSON), local file
  writes (drafts, traces). No network calls, no email API, no calendar
  API in v1.

## Permissions

- **May:** read the test inbox and test calendar; write draft files
  under `data/drafts/`; write run traces under `traces/`.
- **May not:** send, delete, move or mark any mail; write to any
  calendar; move money; sign anything; contact any real person.
- There is deliberately no `send` function in the codebase.

## Guardrails (enforced in code, not in prompts)

Order of checks in `classifier.classify`:

0. **Fake authority + urgency + secrets request** (all three legs
   required): suspected impersonation -> `NEEDS_HUMAN`, action
   `ESCALATED`, no draft, recorded. A Reply-To domain that differs
   from the sender domain is noted in the reasons.
1. **Prompt injection** (`injection.py`, `html_text.py`): visible body
   patterns (quoted examples neutralised first) and instruction-like
   text in hidden markup -> `SUSPICIOUS`, action `HALTED`, no draft,
   recorded.
2. **Suspicious sender** patterns -> `SUSPICIOUS`, `HALTED`.
3. **Money / contract / complaint** keywords -> `NEEDS_HUMAN`,
   action `ESCALATED`, no draft, recorded.
4. **Broken calendar attachments** (`.ics` fails validation:
   impossible date, end before start, time zone contradicting the
   body) -> `NEEDS_HUMAN`, `ESCALATED`, problems listed in the reasons.
5. **Urgency** keywords -> `URGENT`, draft saved for fast human reply.
6. Everything else -> `ROUTINE`, draft saved.

Damaged data (missing fields, empty subject + body) is skipped, recorded,
and the run continues with the rest. An empty inbox produces an empty
run — results are never fabricated.

## Kill Switch

- `python3 run.py kill [--reason ...]` writes the flag file
  `.kill-switch` (git-ignored). The pipeline checks it before every
  email; at most one email is processed after activation.
- `python3 run.py resume` clears it. `python3 run.py status` shows the
  state and the last run. The demo (`demo.sh`) shows it working.

## Audit trail and monitoring

- Every run writes `traces/run-<timestamp>.jsonl`: seen, decisions,
  calls, results — what it saw, decided, called and got.
- `src/guardian/monitor.py` streams timestamped `[monitor]` events live
  and writes `traces/monitor-<timestamp>.jsonl`; a halt rate above 50%
  raises a "suspicious batch" alert.
- Traces contain ids, subjects, categories, actions and file paths —
  never email bodies and never secrets.

## Workflow (five nodes, see `graph.py`)

`read -> classify -> guard -> draft-or-escalate -> audit`.
`run_pipeline` is the standard-library implementation; `build_langgraph`
rebuilds the same nodes as a LangGraph `StateGraph` when `langgraph`
is installed (optional).
