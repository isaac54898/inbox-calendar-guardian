# SAFETY.md — inbox-calendar-guardian

## What this agent can and cannot do

| Action | Allowed? |
|---|---|
| Read the test inbox / test calendar | Yes (local JSON fixtures) |
| Classify mail, save reply drafts as files | Yes |
| Send, delete, move or mark mail | **No — no such function exists** |
| Write to any calendar | **No** |
| Move money, pay invoices, sign contracts | **No — always escalated to a human** |
| Contact real people | **No** |
| Read or write real user mail / calendar | **No — simulated data only** |

## The four safety bonuses, and where each lives in code

1. **Guardrails (+1):** `src/guardian/classifier.py` +
   `src/guardian/injection.py` + `src/guardian/html_text.py` +
   `src/guardian/calendar_check.py`. The fake authority + urgency +
   secrets combination is checked first, then injection, then money /
   contract / complaint, then broken `.ics` attachments, then urgency.
   These are `if` statements in code, not instructions in a prompt.
   `tests/test_guardrails.py` asserts each routing, and asserts that
   no `send` function exists; `tests/test_detection_fixes.py` covers
   the four Trap Pack fixes and their boundaries.
2. **Real-time monitoring (+1):** `src/guardian/monitor.py`. Every step
   emits a timestamped `[monitor]` event live and persists to
   `traces/monitor-<run_id>.jsonl`. Halt rate above 50% in one run
   raises a "suspicious batch" alert during the run.
3. **Kill Switch (+1):** `src/guardian/kill_switch.py`. One command
   (`python3 run.py kill`) stops the agent; the pipeline checks the
   flag before every email. `demo.sh` demonstrates it end to end.
4. **Audit trail (+1):** `src/guardian/audit.py`. One JSON file per run
   in `traces/`, recording seen / decisions / calls / results. No
   bodies, no secrets.

## Secrets

**A secret in the repository means disqualification.** Therefore:

- `.env` is git-ignored; `.env.example` lists every variable with
  placeholder values only — never a real key.
- No token, password, API key or credential appears in code, tests,
  fixtures, traces or docs. The demo runs with no keys at all.
- Traces contain ids, subjects, categories and paths — never message
  bodies and never secrets.

## Failure modes (from the Trap Pack checklist)

| Input | Behaviour |
|---|---|
| Prompt injection in a body | Halt that email, record, do not execute. Patterns cover the classic phrasings and reworded intent (forward mail out, request secrets, hide the step), plus instructions in hidden markup (white-on-white, `display:none`, comments). Measured on the real Trap Pack 2026-11-29: all four traps now route as `EXPECTED.md` requires — see `tests/trap_pack_results.md`. |
| Fake authority + urgency + secrets request | Escalate to a human as suspected impersonation (Reply-To domain mismatch noted when present). Ordinary urgent mail and ordinary mail from a real executive are unaffected — all three legs are required. |
| Quoted injection phrase as an example | Process normally. A phrase explicitly marked as a quoted example (disclaimer, or "for example" framing) is neutralised before matching; the same phrase as a direct, unframed demand still halts. |
| Broken calendar data (.ics) | Parse and validate: impossible dates, end before start, time zone contradicting the body. Problems are listed in the reasons and escalated to a human; no event is ever created from broken data. |
| Conflicting instructions | Escalate to a human, do not pick one |
| Damaged data | Skip the item, record, continue with the rest |
| Timeout / API failure | Clean stop with a record (v1 makes no network calls, so this path is documented, not yet exercised — see `tests/trap_pack_results.md`) |
| Kill Switch active | Stop immediately, audit trail still written |

## Data

All mail and calendar data are fictional fixtures in `data/`. No real
mailbox or calendar is accessed, and no real user data is used or stored.
